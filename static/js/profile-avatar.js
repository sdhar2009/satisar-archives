// Profile page: one optional profile photo, framed in the browser.
// ==========================================================================
// Picking a photo opens a small circular cropper: drag the picture under the
// fixed round frame and zoom between 1x and 3x, then "Apply crop" renders
// exactly the framed square to a 512px WebP on a canvas. Only that Blob is
// uploaded. "Save photo" posts just that file to /api/profile/photo, which
// re-encodes it again — that pass is the one that strips EXIF — stores it under
// profiles/ and updates the profile without touching any text edits. The same
// hidden field still feeds "Save profile" for a pending photo or removal.
//
// No libraries and no inline script: the crop is Canvas 2D plus Pointer
// Events, which keeps script-src at 'self'. Escape closes the dialog natively.
// Old browsers without <dialog> fall back to uploading the whole photo.
// ==========================================================================
(function () {
  const input = document.querySelector('[data-avatar-input]');
  if (!input) return;

  const uploadInput = document.querySelector('[data-avatar-upload]');
  const preview = document.querySelector('[data-avatar-preview]');
  const chooseLabel = document.querySelector('[data-avatar-choose]');
  const removeButton = document.querySelector('[data-avatar-remove]');
  const saveButton = document.querySelector('[data-avatar-save]');
  const hiddenPath = document.querySelector('[data-avatar-path]');
  const navAvatar = document.querySelector('.nav-avatar .byline-avatar');
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';
  const status = document.querySelector('[data-avatar-status]');
  const cropper = document.querySelector('[data-avatar-cropper]');
  const stage = cropper ? cropper.querySelector('[data-avatar-crop-stage]') : null;
  const cropImage = cropper ? cropper.querySelector('[data-avatar-crop-image]') : null;
  const zoomInput = cropper ? cropper.querySelector('[data-avatar-zoom]') : null;
  const applyButton = cropper ? cropper.querySelector('[data-avatar-apply]') : null;
  const cancelButton = cropper ? cropper.querySelector('[data-avatar-cancel]') : null;
  const cropStatus = cropper ? cropper.querySelector('[data-avatar-crop-status]') : null;

  const MAX_BYTES = 2 * 1024 * 1024;
  const EDGE = 512;
  const MAX_ZOOM = 3;
  const SUPPORTED = /^image\/(jpeg|png|webp)$/i;

  // Everything the frame needs: the decoded image, where it sits under the
  // circle, and how much the member has zoomed in on it.
  const framing = {
    image: null,
    url: '',
    zoom: 1,
    panX: 0,
    panY: 0,
    base: 1,
    frame: 240,
    width: 0,
    height: 0,
    drag: null,
  };
  let pendingBlob = null;
  let previewUrl = '';
  let pendingRemove = false;
  const originalPreviewHtml = preview ? preview.innerHTML : '';
  const AVATAR_COLORS = ['moss', 'clay', 'river', 'saffron', 'walnut', 'pine'];

  const say = (message, isError, isBusy) => {
    if (!status) return;
    status.textContent = message || '';
    status.classList.toggle('is-error', Boolean(isError));
    status.classList.toggle('is-success', Boolean(message) && !isError && !isBusy);
  };

  const paintAvatar = (target, url, color, initial) => {
    if (!target) return;
    if (color) {
      AVATAR_COLORS.forEach((name) => target.classList.remove('avatar-' + name));
      target.classList.add('avatar-' + color);
    }
    target.innerHTML = '';
    if (url) {
      const face = document.createElement('img');
      face.src = url;
      face.alt = '';
      face.decoding = 'async';
      face.width = 160;
      face.height = 160;
      target.appendChild(face);
    } else {
      target.textContent = initial || '';
    }
  };

  const setSaveVisible = (visible) => {
    if (!saveButton) return;
    saveButton.hidden = !visible;
    saveButton.disabled = false;
    saveButton.textContent = 'Save photo';
  };

  const sayCrop = (message) => {
    if (cropStatus) cropStatus.textContent = message || '';
  };

  const showPreview = (url) => {
    if (!preview) return;
    preview.innerHTML = '';
    const face = document.createElement('img');
    face.src = url;
    face.alt = '';
    face.decoding = 'async';
    preview.appendChild(face);
  };

  // ---------------------------------------------------------------- cropping

  const scale = () => framing.base * framing.zoom;

  // Keep the circle covered: pan is limited to whatever image hangs past the
  // frame on each axis. At 1x the short side is exactly the frame, so that
  // axis cannot move at all.
  const clampPan = () => {
    const factor = scale();
    const maxX = Math.max(0, (framing.width * factor - framing.frame) / 2);
    const maxY = Math.max(0, (framing.height * factor - framing.frame) / 2);
    framing.panX = Math.min(maxX, Math.max(-maxX, framing.panX));
    framing.panY = Math.min(maxY, Math.max(-maxY, framing.panY));
  };

  // The image is laid out at its natural size with transform-origin 0 0, so
  // this translate is the top-left corner of the picture in frame pixels.
  const paint = () => {
    if (!cropImage || !framing.image) return;
    const factor = scale();
    const x = framing.frame / 2 + framing.panX - (framing.width * factor) / 2;
    const y = framing.frame / 2 + framing.panY - (framing.height * factor) / 2;
    cropImage.style.transform = 'translate(' + x + 'px, ' + y + 'px) scale(' + factor + ')';
  };

  const fit = () => {
    if (!stage) return;
    framing.frame = stage.clientWidth || 240;
    const shortSide = Math.min(framing.width, framing.height) || 1;
    framing.base = framing.frame / shortSide;
    clampPan();
    paint();
  };

  const resetFraming = () => {
    framing.zoom = 1;
    framing.panX = 0;
    framing.panY = 0;
    if (zoomInput) zoomInput.value = '1';
    sayCrop('');
    if (applyButton) applyButton.disabled = false;
  };

  const openCropper = (file) =>
    new Promise((resolve) => {
      if (!cropper || !stage || !cropImage || typeof cropper.showModal !== 'function') {
        resolve(false);
        return;
      }
      const url = URL.createObjectURL(file);
      const image = new Image();
      image.onload = () => {
        framing.image = image;
        framing.url = url;
        framing.width = image.naturalWidth || image.width;
        framing.height = image.naturalHeight || image.height;
        cropImage.style.width = framing.width + 'px';
        cropImage.style.height = framing.height + 'px';
        cropImage.src = url;
        resetFraming();
        cropper.returnValue = '';
        cropper.showModal();
        fit();
        resolve(true);
      };
      image.onerror = () => {
        URL.revokeObjectURL(url);
        resolve(false);
      };
      image.src = url;
    });

  // The framed square, sampled straight from the decoded image.
  const renderCrop = () =>
    new Promise((resolve, reject) => {
      const canvas = document.createElement('canvas');
      canvas.width = EDGE;
      canvas.height = EDGE;
      const context = canvas.getContext('2d');
      if (!context) {
        reject(new Error('This browser could not crop the photo.'));
        return;
      }
      const factor = scale();
      const side = framing.frame / factor;
      const sx = (framing.width - side) / 2 - framing.panX / factor;
      const sy = (framing.height - side) / 2 - framing.panY / factor;
      context.imageSmoothingEnabled = true;
      context.imageSmoothingQuality = 'high';
      context.drawImage(framing.image, sx, sy, side, side, 0, 0, EDGE, EDGE);
      canvas.toBlob(
        (blob) => {
          if (blob) resolve(blob);
          else reject(new Error('The photo could not be cropped. Try a JPG or PNG.'));
        },
        'image/webp',
        0.9
      );
    });

  const releaseCrop = () => {
    if (framing.url) URL.revokeObjectURL(framing.url);
    framing.url = '';
    framing.image = null;
    framing.drag = null;
    if (cropImage) {
      cropImage.removeAttribute('src');
      cropImage.style.transform = '';
    }
    if (stage) stage.classList.remove('is-dragging');
  };

  if (stage) {
    stage.addEventListener('pointerdown', (event) => {
      if (!framing.image || (typeof event.button === 'number' && event.button !== 0)) return;
      framing.drag = {
        id: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        panX: framing.panX,
        panY: framing.panY,
      };
      if (stage.setPointerCapture) stage.setPointerCapture(event.pointerId);
      stage.classList.add('is-dragging');
      event.preventDefault();
    });

    stage.addEventListener('pointermove', (event) => {
      const drag = framing.drag;
      if (!drag || drag.id !== event.pointerId) return;
      framing.panX = drag.panX + (event.clientX - drag.x);
      framing.panY = drag.panY + (event.clientY - drag.y);
      clampPan();
      paint();
      event.preventDefault();
    });

    const endDrag = (event) => {
      if (!framing.drag || framing.drag.id !== event.pointerId) return;
      framing.drag = null;
      stage.classList.remove('is-dragging');
      if (stage.hasPointerCapture && stage.hasPointerCapture(event.pointerId)) {
        stage.releasePointerCapture(event.pointerId);
      }
    };
    stage.addEventListener('pointerup', endDrag);
    stage.addEventListener('pointercancel', endDrag);
  }

  if (zoomInput) {
    zoomInput.addEventListener('input', () => {
      framing.zoom = Math.min(MAX_ZOOM, Math.max(1, Number(zoomInput.value) || 1));
      clampPan();
      paint();
    });
  }

  if (applyButton && cropper) {
    applyButton.addEventListener('click', async () => {
      if (!framing.image) return;
      applyButton.disabled = true;
      sayCrop('Preparing the crop…');
      try {
        pendingBlob = await renderCrop();
        cropper.close('apply');
      } catch (err) {
        pendingBlob = null;
        sayCrop(err.message || 'The photo could not be cropped.');
        applyButton.disabled = false;
      }
    });
  }

  if (cancelButton && cropper) {
    cancelButton.addEventListener('click', () => {
      cropper.close('cancel');
    });
  }

  if (cropper) {
    cropper.addEventListener('close', () => {
      const blob = pendingBlob;
      pendingBlob = null;
      releaseCrop();
      if (cropper.returnValue === 'apply' && blob) stageAvatar(blob);
    });
  }

  window.addEventListener('resize', () => {
    if (cropper && cropper.open && framing.image) fit();
  });

  // ---------------------------------------------------------------- uploading

  const shrink = (file) =>
    new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const image = new Image();
      image.onload = () => {
        URL.revokeObjectURL(url);
        const factor = Math.min(1, EDGE / Math.max(image.width, image.height));
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(image.width * factor));
        canvas.height = Math.max(1, Math.round(image.height * factor));
        const context = canvas.getContext('2d');
        if (!context) {
          reject(new Error('This browser could not prepare the photo.'));
          return;
        }
        context.drawImage(image, 0, 0, canvas.width, canvas.height);
        canvas.toBlob(
          (blob) => {
            if (blob) resolve(blob);
            else reject(new Error('The photo could not be prepared. Try a JPG or PNG.'));
          },
          'image/webp',
          0.82
        );
      };
      image.onerror = () => {
        URL.revokeObjectURL(url);
        reject(new Error('That file is not a photo this browser can read. Try a JPG or PNG.'));
      };
      image.src = url;
    });

  // The crop is staged in a real file input, so the browser sends it with the
  // normal profile POST. Nothing reaches Storage until “Save profile” is used.
  const stageAvatar = (blob) => {
    if (!uploadInput) {
      say('This browser cannot attach the photo. Try a newer browser.', true);
      return;
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(blob);
    const file = new File([blob], 'profile.webp', { type: 'image/webp' });
    const transfer = new DataTransfer();
    transfer.items.add(file);
    uploadInput.files = transfer.files;
    showPreview(previewUrl);
    pendingRemove = false;
    if (chooseLabel) chooseLabel.textContent = 'Replace photo';
    if (removeButton) removeButton.hidden = false;
    setSaveVisible(true);
    say('Photo ready — choose “Save photo” to keep it.');
  };

  const savePhoto = async () => {
    if (!saveButton) return;
    if (!pendingRemove && (!uploadInput || !uploadInput.files || !uploadInput.files.length)) {
      say('Choose a photo first.', true);
      return;
    }
    saveButton.disabled = true;
    saveButton.textContent = 'Saving…';
    say('Saving…', false, true);
    try {
      const body = new FormData();
      if (pendingRemove) {
        body.append('remove', '1');
      } else {
        const file = uploadInput.files[0];
        body.append('avatar_image', file, file.name || 'profile.webp');
      }
      const response = await fetch('/api/profile/photo', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'X-CSRF-Token': csrfToken, Accept: 'application/json' },
        body,
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) {
        throw new Error(result.error || 'The photo could not be saved. Please try again.');
      }
      if (hiddenPath) hiddenPath.value = result.avatar_path || '';
      if (uploadInput) uploadInput.value = '';
      if (pendingRemove) {
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl = '';
        if (removeButton) removeButton.hidden = true;
        if (chooseLabel) chooseLabel.textContent = 'Add a photo';
        paintAvatar(preview, '', result.avatar_color, result.initial);
        paintAvatar(navAvatar, '', result.avatar_color, result.initial);
      } else {
        if (removeButton) removeButton.hidden = false;
        if (chooseLabel) chooseLabel.textContent = 'Replace photo';
        paintAvatar(navAvatar, result.avatar_url || previewUrl, result.avatar_color, result.initial);
      }
      pendingRemove = false;
      say('Photo saved');
      setSaveVisible(false);
    } catch (error) {
      say(error.message || 'The photo could not be saved. Please try again.', true);
      saveButton.disabled = false;
      saveButton.textContent = 'Save photo';
      saveButton.hidden = false;
    }
  };

  if (saveButton) saveButton.addEventListener('click', savePhoto);

  input.addEventListener('change', async () => {
    const file = (input.files || [])[0];
    input.value = '';
    if (!file) return;

    if (!SUPPORTED.test(file.type)) {
      say('Choose a JPG, PNG or WebP photo.', true);
      return;
    }
    if (file.size > MAX_BYTES) {
      say('Keep the photo under 2 MB.', true);
      return;
    }
    say('');

    const opened = await openCropper(file);
    if (opened) return; // the dialog's close handler stages the crop

    say('Preparing your photo…');
    try {
      stageAvatar(await shrink(file));
    } catch (err) {
      say(err.message || 'The photo could not be added.', true);
    }
  });

  if (removeButton) {
    removeButton.addEventListener('click', (event) => {
      event.preventDefault();
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = '';
      if (uploadInput) uploadInput.value = '';
      if (hiddenPath) hiddenPath.value = '';
      if (preview) preview.innerHTML = originalPreviewHtml;
      if (removeButton) removeButton.hidden = true;
      if (chooseLabel) chooseLabel.textContent = 'Add a photo';
      pendingRemove = true;
      setSaveVisible(true);
      say('Photo will be removed — choose “Save photo” to keep it.');
    });
  }

  window.addEventListener('pagehide', () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
  });
})();
