// Contribute page: prepare, add and submit up to five photographs.
(function () {
  const card = document.querySelector('[data-contribution-form]');
  if (!card) return;
  const form = card.querySelector('form');
  if (!form) return;

  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';
  const status = form.querySelector('[data-form-status]');
  const submit = form.querySelector('button[type="submit"]');
  const submitLabel = form.querySelector('[data-submit-label]');
  const pathsInput = form.querySelector('[data-photo-paths]');
  const fileInput = form.querySelector('[data-photo-input]');
  const photoPicker = form.querySelector('[data-photo-picker]');
  const photoPickerLabel = form.querySelector('[data-photo-picker-label]');
  const photoList = form.querySelector('[data-photo-list]');
  const photoStatus = form.querySelector('[data-photo-status]');
  const storyInput = form.querySelector('[name="storyText"]');
  const storyCounter = form.querySelector('[data-story-counter]');
  const lightbox = form.querySelector('[data-photo-lightbox]');
  const lightboxImage = form.querySelector('[data-photo-lightbox-image]');
  const lightboxClose = form.querySelector('[data-photo-lightbox-close]');
  const contributionPhotoInput = form.querySelector('[data-contribution-photo]');
  const contributionPhotoLabel = form.querySelector('[data-contribution-photo-label]');
  if (contributionPhotoInput && contributionPhotoLabel) {
    contributionPhotoInput.addEventListener('change', () => {
      const chosen = contributionPhotoInput.files && contributionPhotoInput.files[0];
      contributionPhotoLabel.textContent = chosen ? chosen.name : 'Choose a photo';
    });
  }
  const docField = form.querySelector('[data-doc-field]');
  const docEmpty = form.querySelector('[data-doc-empty]');
  const docAttach = form.querySelector('[data-doc-attach]');
  const docNote = form.querySelector('[data-doc-note]');
  const docActions = form.querySelector('[data-doc-actions]');
  const docPickers = Array.from(form.querySelectorAll('[data-doc-picker]'));
  const docInput = form.querySelector('[data-doc-input]');
  const docRemove = form.querySelector('[data-doc-remove]');
  const docName = form.querySelector('[data-doc-name]');
  const docStatus = form.querySelector('[data-doc-status]');
  const docPreview = form.querySelector('[data-doc-preview]');
  const docPages = form.querySelector('[data-doc-pages]');
  const docCaption = form.querySelector('[data-doc-caption]');
  const docScanNote = form.querySelector('[data-doc-scan-note]');
  const titleInput = form.querySelector('[name="storyTitle"]');
  const typeSelect = form.querySelector('[name="contributionType"]');
  const songFields = form.querySelector('[data-song-fields]');
  const memoryField = form.querySelector('[data-memory-field]');
  const titleLabel = form.querySelector('[data-title-label]');
  const lyricsInput = form.querySelector('[name="lyrics"]');
  const maxPhotos = 5;
  const minStoryCharacters = 30;
  const maxStoryCharacters = 50000;
  const maxDocumentBytes = 25 * 1024 * 1024;
  const documentExtensions = ['.pdf', '.docx', '.txt'];
  const photos = [];
  let uploading = false;
  let documentFile = null;
  let autoFilledText = '';
  let docBusy = false;
  let docError = false;
  let previewToken = 0;

  const say = (node, message, isError) => {
    if (!node) return;
    node.textContent = message || '';
    node.classList.toggle('is-error', Boolean(isError));
    node.classList.toggle('is-success', Boolean(message) && !isError);
  };
  const field = (name) => form.querySelector('[name="' + name + '"]');

  const updateStoryCounter = () => {
    if (!storyInput || !storyCounter) return;
    const length = storyInput.value.length;
    storyCounter.textContent = length.toLocaleString() + ' / ' + maxStoryCharacters.toLocaleString() + ' characters';
    storyCounter.classList.toggle('is-too-short', length < (documentFile ? 1 : minStoryCharacters));
    storyCounter.classList.toggle('is-too-long', length > maxStoryCharacters);
  };

  // ------------------------------------------------------------------
  // DRAFT AUTO-SAVE — text only, never photographs or the CSRF token
  // ------------------------------------------------------------------
  // A long memory written on a phone should survive an accidental reload.
  // The draft is a convenience, not a copy of the archive: it is cleared the
  // moment a submission succeeds, and "Clear draft" removes it at any time.
  const DRAFT_KEY = 'satisar-contribute-draft-v1';
  const DRAFT_FIELDS = ['contributorName', 'email', 'contributionType', 'storyTitle', 'category',
                        'location', 'timePeriod', 'storyText', 'occasion', 'lyrics',
                        'meaningNotes', 'contributorAttribution',
                        'include_name', 'include_handle'];
  const draftPill = document.querySelector('[data-draft-pill]');
  const draftMessage = document.querySelector('[data-draft-message]');
  const draftClear = document.querySelector('[data-draft-clear]');
  const draftDismiss = document.querySelector('[data-draft-dismiss]');
  let draftTimer = null;

  const draftStore = () => {
    try {
      return window.localStorage;
    } catch (error) {
      return null; // private mode: the form still works, it just cannot remember.
    }
  };

  const hideDraftPill = () => {
    if (draftPill) draftPill.hidden = true;
  };

  const isSong = () => Boolean(typeSelect && typeSelect.value === 'song');
  const syncContributionType = () => {
    const song = isSong();
    if (songFields) songFields.hidden = !song;
    if (memoryField) memoryField.hidden = song;
    if (titleLabel) titleLabel.textContent = song ? 'Song title' : 'Story title';
  };

  const readDraft = () => {
    const store = draftStore();
    if (!store) return null;
    try {
      const raw = store.getItem(DRAFT_KEY);
      const data = raw ? JSON.parse(raw) : null;
      return data && data.values && typeof data.values === 'object' ? data : null;
    } catch (error) {
      return null;
    }
  };

  const clearDraft = () => {
    const store = draftStore();
    if (store) {
      try { store.removeItem(DRAFT_KEY); } catch (error) { /* nothing to clear */ }
    }
    hideDraftPill();
  };

  const saveDraft = () => {
    const store = draftStore();
    if (!store) return;
    const values = {};
    let hasContent = false;
    DRAFT_FIELDS.forEach((name) => {
      const input = field(name);
      if (!input) return;
      if (input.type === 'checkbox') {
        values[name] = Boolean(input.checked);
        return;
      }
      const value = String(input.value || '');
      values[name] = value;
      if (value.trim() && !(name === 'contributionType' && value === 'memory')) {
        hasContent = true;
      }
    });
    try {
      if (hasContent) store.setItem(DRAFT_KEY, JSON.stringify({ values, saved_at: Date.now() }));
      else store.removeItem(DRAFT_KEY);
    } catch (error) {
      /* A full or blocked store must never interrupt writing. */
    }
  };

  const queueDraftSave = () => {
    window.clearTimeout(draftTimer);
    draftTimer = window.setTimeout(saveDraft, 400);
  };

  const savedDraft = readDraft();
  if (savedDraft) {
    let restored = false;
    DRAFT_FIELDS.forEach((name) => {
      const input = field(name);
      const value = savedDraft.values[name];
      if (!input) return;
      if (input.type === 'checkbox') {
        if (typeof value === 'boolean') {
          input.checked = value;
          restored = true;
        }
        return;
      }
      if (typeof value !== 'string' || !value.trim() || input.value) return;
      input.value = value;
      restored = true;
    });
    if (restored && draftPill) {
      if (draftMessage) draftMessage.textContent = 'Draft restored';
      draftPill.hidden = false;
    }
  }
  syncContributionType();
  if (typeSelect) typeSelect.addEventListener('change', syncContributionType);

  DRAFT_FIELDS.forEach((name) => {
    const input = field(name);
    if (!input) return;
    input.addEventListener('input', queueDraftSave);
    input.addEventListener('change', queueDraftSave);
  });
  if (storyInput) storyInput.addEventListener('input', updateStoryCounter);
  updateStoryCounter();
  if (draftClear) draftClear.addEventListener('click', clearDraft);
  if (draftDismiss) draftDismiss.addEventListener('click', hideDraftPill);

  // Keep the draft when a guest leaves for the Profile sign-in page.
  document.querySelectorAll('[data-draft-signin]').forEach((link) => {
    link.addEventListener('click', saveDraft);
  });
  window.addEventListener('pagehide', saveDraft);

  // "Include my" card: show the anonymous hint only when nothing is ticked.
  const attributionBoxes = Array.from(form.querySelectorAll('[data-attribution-checkbox]'));
  const attributionAnon = form.querySelector('[data-attribution-anon]');
  const updateAttribution = () => {
    if (!attributionAnon) return;
    attributionAnon.hidden = attributionBoxes.some((box) => box.checked);
  };
  attributionBoxes.forEach((box) => box.addEventListener('change', updateAttribution));
  updateAttribution();

  const writePaths = () => {
    // Photographs now travel as files with the submit, so no path is sent ahead.
    if (pathsInput) pathsInput.value = '[]';
  };

  const closeLightbox = () => {
    if (lightbox && lightbox.open) lightbox.close();
  };

  if (lightboxClose) lightboxClose.addEventListener('click', closeLightbox);
  if (lightbox) {
    lightbox.addEventListener('click', (event) => {
      if (event.target === lightbox) closeLightbox();
    });
  }

  const renderPhotos = () => {
    if (photoPicker) {
      const count = photos.length;
      if (photoPickerLabel) photoPickerLabel.textContent = count ? 'Add more photos' : 'Add photos';
      photoPicker.hidden = count >= maxPhotos;
      if (fileInput) fileInput.setAttribute('aria-label', count ? 'Choose more photos to add' : 'Choose photos to add');
    }
    if (!photoList) return;
    photoList.textContent = '';
    photoList.hidden = photos.length === 0;
    photos.forEach((photo, index) => {
      const item = document.createElement('figure');
      item.className = 'photo-preview-card';
      const open = document.createElement('button');
      open.type = 'button';
      open.className = 'photo-preview-open';
      open.setAttribute('aria-label', 'Open photo ' + (index + 1) + ' preview');
      const image = document.createElement('img');
      image.src = photo.url;
      image.alt = 'Preview of photo ' + (index + 1);
      image.loading = 'lazy';
      open.appendChild(image);
      open.addEventListener('click', () => {
        if (!lightbox || !lightboxImage || typeof lightbox.showModal !== 'function') return;
        lightboxImage.src = photo.url;
        lightboxImage.alt = 'Photo ' + (index + 1) + ' preview';
        lightbox.showModal();
      });
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'photo-remove';
      remove.setAttribute('aria-label', 'Remove photo ' + (index + 1) + ' from this submission');
      remove.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg>';
      remove.addEventListener('click', () => {
        const [removed] = photos.splice(index, 1);
        if (removed && removed.url) URL.revokeObjectURL(removed.url);
        closeLightbox();
        writePaths();
        renderPhotos();
        say(photoStatus, photos.length
          ? photos.length + ' of ' + maxPhotos + ' photos ready.'
          : '');
      });
      item.append(open, remove);
      photoList.appendChild(item);
    });
    writePaths();
  };

  const shrink = (file) => new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      URL.revokeObjectURL(url);
      const scale = Math.min(1, 1600 / Math.max(image.width, image.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(image.width * scale));
      canvas.height = Math.max(1, Math.round(image.height * scale));
      const context = canvas.getContext('2d');
      if (!context) {
        reject(new Error('The photo could not be prepared in this browser.'));
        return;
      }
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      canvas.toBlob((blob) => {
        if (blob) resolve(blob);
        else reject(new Error('The photo could not be prepared.'));
      }, 'image/webp', 0.82);
    };
    image.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('That file is not a photograph this browser can read. Try a JPG or PNG.'));
    };
    image.src = url;
  });

  if (fileInput && pathsInput) {
    fileInput.addEventListener('change', () => {
      const chosen = Array.from(fileInput.files || []);
      fileInput.value = '';
      if (!chosen.length) return;
      if (photos.length + chosen.length > maxPhotos) {
        say(photoStatus, 'You can add up to ' + maxPhotos + ' photos. Remove one before adding more.', true);
        return;
      }
      chosen.forEach((file) => photos.push({ file, url: URL.createObjectURL(file) }));
      renderPhotos();
      say(photoStatus, photos.length + ' of ' + maxPhotos + ' photos ready. They upload when you submit.');
    });
  }

  // ------------------------------------------------------------------
  // OPTIONAL DOCUMENT — preview the first pages, then read its text
  // ------------------------------------------------------------------
  // The file itself is never kept locally. PDF.js draws the thumbnails; the
  // server reads a copy in memory and returns text for the story box.
  const fileSizeLabel = (bytes) => bytes < 1024 * 1024
    ? Math.max(1, Math.round(bytes / 1024)) + ' KB'
    : (bytes / (1024 * 1024)).toFixed(1) + ' MB';

  // Three visual states share one file input: the inline empty-state prompt,
  // the quiet "Attach a document" trigger beside the character hint, and the
  // compact attached-file bar below the metadata row.
  const syncDocumentUI = () => {
    const hasFile = Boolean(documentFile);
    const hasText = Boolean(storyInput && storyInput.value.trim());
    const showBar = hasFile || docBusy || docError;
    if (docEmpty) docEmpty.hidden = showBar || hasText;
    if (docAttach) docAttach.hidden = !hasText || showBar;
    if (docField) docField.hidden = !showBar;
    if (docNote) docNote.hidden = !(hasFile && !docBusy);
    if (docActions) docActions.hidden = !hasFile;
  };

  const resetDocumentView = () => {
    if (docPages) docPages.textContent = '';
    if (docPreview) docPreview.hidden = true;
    if (docCaption) docCaption.textContent = '';
    if (docScanNote) docScanNote.hidden = true;
    if (docName) { docName.textContent = ''; docName.hidden = true; }
    if (docField) docField.classList.remove('is-invalid');
    say(docStatus, '');
    syncDocumentUI();
  };

  const clearDocument = () => {
    previewToken += 1;
    documentFile = null;
    autoFilledText = '';
    docBusy = false;
    docError = false;
    if (docInput) docInput.value = '';
    if (submit && !uploading) submit.disabled = false;
    resetDocumentView();
    updateStoryCounter();
  };

  const renderPdfPreview = async (file) => {
    const pdfjs = window.pdfjsLib;
    if (!pdfjs || !docPages || !docPreview) return;
    pdfjs.GlobalWorkerOptions.workerSrc = '/static/vendor/pdfjs/pdf.worker.min.js';
    const token = previewToken;
    const data = await file.arrayBuffer();
    const pdf = await pdfjs.getDocument({ data }).promise;
    if (token !== previewToken || documentFile !== file) return;
    docPages.textContent = '';
    const shown = Math.min(5, pdf.numPages);
    if (docCaption) {
      docCaption.textContent = pdf.numPages > 5
        ? 'Showing first 5 of ' + pdf.numPages + ' pages · Full original PDF will be submitted'
        : pdf.numPages + ' pages · Full original PDF will be submitted';
    }
    docPreview.hidden = false;
    for (let number = 1; number <= shown; number += 1) {
      const page = await pdf.getPage(number);
      if (token !== previewToken || documentFile !== file) return;
      const base = page.getViewport({ scale: 1 });
      const viewport = page.getViewport({ scale: Math.min(2, 170 / base.width) });
      const canvas = document.createElement('canvas');
      canvas.width = Math.ceil(viewport.width);
      canvas.height = Math.ceil(viewport.height);
      const context = canvas.getContext('2d');
      if (!context) continue;
      // Print intent avoids requestAnimationFrame: a background tab would
      // otherwise pause the thumbnail render until the user returns.
      await page.render({ canvasContext: context, viewport, intent: 'print' }).promise;
      const figure = document.createElement('figure');
      figure.className = 'document-page';
      const caption = document.createElement('figcaption');
      caption.textContent = 'Page ' + number;
      figure.append(canvas, caption);
      docPages.appendChild(figure);
    }
  };

  const useExtractedText = (text) => {
    if (!storyInput) return false;
    const current = storyInput.value;
    if (current.trim() && current !== autoFilledText) {
      const replace = window.confirm(
        'Replace the text you already wrote with the text from this document?'
      );
      if (!replace) return false;
    }
    storyInput.value = text;
    autoFilledText = text;
    updateStoryCounter();
    queueDraftSave();
    return true;
  };

  const extractDocument = async (file) => {
    docBusy = true;
    docError = false;
    if (submit) submit.disabled = true;
    say(docStatus, 'Reading the document…');
    syncDocumentUI();
    const body = new FormData();
    body.append('document', file, file.name);
    try {
      const response = await fetch('/api/extract-story-doc', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'X-CSRF-Token': csrfToken, Accept: 'application/json' },
        body,
      });
      const payload = await response.json().catch(() => ({}));
      if (documentFile !== file) return;
      if (!response.ok) throw new Error(payload.error || 'The document could not be read.');
      const isPdf = /\.pdf$/i.test(file.name);
      const text = String(payload.text || '').trim();
      if (titleInput && !titleInput.value.trim() && payload.suggested_title) {
        titleInput.value = String(payload.suggested_title).slice(0, 120);
        queueDraftSave();
      }
      if (payload.is_scanned) {
        if (docScanNote) docScanNote.hidden = false;
        say(docStatus, 'Scanned document ready to send.');
      } else if (text) {
        const used = useExtractedText(text);
        say(docStatus, used
          ? 'Text added from the document. You can edit it.'
          : 'Document ready to send. Your own text was kept.');
      } else {
        if (isPdf && docScanNote) docScanNote.hidden = false;
        say(docStatus, 'No selectable text was found. Add a title and a brief summary below.');
      }
    } catch (error) {
      if (documentFile === file) say(docStatus, error.message || 'The document could not be read.', true);
    } finally {
      if (documentFile === file) {
        docBusy = false;
        if (submit && !uploading) submit.disabled = false;
        syncDocumentUI();
      }
    }
  };

  docPickers.forEach((picker) => {
    picker.addEventListener('click', () => {
      if (docInput && !docBusy) docInput.click();
    });
  });
  if (storyInput) {
    storyInput.addEventListener('input', syncDocumentUI);
  }

  if (docInput) {
    docInput.addEventListener('change', () => {
      const file = (docInput.files || [])[0];
      docInput.value = '';
      if (!file) return;
      clearDocument();
      const dot = file.name.lastIndexOf('.');
      const extension = dot >= 0 ? file.name.slice(dot).toLowerCase() : '';
      if (!documentExtensions.includes(extension)) {
        docError = true;
        if (docField) docField.classList.add('is-invalid');
        say(docStatus, 'Use a .pdf, .docx or .txt file.', true);
        syncDocumentUI();
        return;
      }
      if (!file.size || file.size > maxDocumentBytes) {
        docError = true;
        if (docField) docField.classList.add('is-invalid');
        say(docStatus, 'Keep the document under 25 MB.', true);
        syncDocumentUI();
        return;
      }
      documentFile = file;
      if (docName) {
        docName.textContent = file.name + ' · ' + fileSizeLabel(file.size);
        docName.hidden = false;
      }
      updateStoryCounter();
      syncDocumentUI();
      if (extension === '.pdf') {
        renderPdfPreview(file).catch(() => {
          if (documentFile === file) {
            say(docStatus, 'The page preview could not be drawn, but the document is ready to send.', true);
          }
        });
      }
      extractDocument(file);
    });
  }
  if (docRemove) docRemove.addEventListener('click', clearDocument);
  syncDocumentUI();

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (uploading) {
      say(status, 'Wait for the photos to finish first.', true);
      return;
    }
    if (docBusy) {
      say(status, 'Wait for the document to finish reading first.', true);
      return;
    }
    if (isSong()) {
      const lyricsLength = lyricsInput ? lyricsInput.value.length : 0;
      if (lyricsLength < 10 || lyricsLength > maxStoryCharacters) {
        say(status, 'Add the song lyrics between 10 and 50,000 characters.', true);
        if (lyricsInput) lyricsInput.focus();
        return;
      }
    } else {
      const storyLength = storyInput ? storyInput.value.length : 0;
      const minimumLength = documentFile ? 1 : minStoryCharacters;
      if (storyLength < minimumLength || storyLength > maxStoryCharacters) {
        say(status, documentFile
          ? 'Add a short summary so the archive desk can place the document.'
          : 'Your memory should be between 30 and 50,000 characters.', true);
        if (storyInput) storyInput.focus();
        return;
      }
    }
    if (submit) submit.disabled = true;
    if (submitLabel) submitLabel.textContent = 'Sending…';
    say(status, '');
    const payload = {
      contributorName: (field('contributorName') || {}).value || '',
      email: (field('email') || {}).value || '',
      contributionType: (field('contributionType') || {}).value || 'memory',
      storyTitle: (field('storyTitle') || {}).value || '',
      category: (field('category') || {}).value || '',
      storyText: (field('storyText') || {}).value || '',
      location: (field('location') || {}).value || '',
      timePeriod: (field('timePeriod') || {}).value || '',
      occasion: (field('occasion') || {}).value || '',
      lyrics: (field('lyrics') || {}).value || '',
      meaningNotes: (field('meaningNotes') || {}).value || '',
      contributorAttribution: (field('contributorAttribution') || {}).value || '',
      submissionConsent: Boolean(field('submissionConsent') && field('submissionConsent').checked),
      publicationPermission: Boolean(field('publicationPermission') && field('publicationPermission').checked),
      include_name: Boolean(field('include_name') && field('include_name').checked),
      include_handle: Boolean(field('include_handle') && field('include_handle').checked),
      image_paths: [],
      photo_caption: (field('photo_caption') || {}).value || '',
      website: (field('website') || {}).value || '',
    };
    const contributionPhoto = contributionPhotoInput && contributionPhotoInput.files
      ? contributionPhotoInput.files[0] : null;

    // Resize each selected photograph now, then send the files with this one
    // request. An abandoned form has therefore uploaded nothing.
    const preparedPhotos = [];
    if (photos.length) {
      uploading = true;
      if (submit) submit.disabled = true;
      say(status, 'Preparing ' + photos.length + (photos.length === 1 ? ' photo…' : ' photos…'));
      try {
        for (const photo of photos) preparedPhotos.push(await shrink(photo.file));
      } catch (error) {
        uploading = false;
        if (submit) submit.disabled = false;
        say(status, error.message || 'A photo could not be prepared.', true);
        return;
      }
    }

    let requestBody;
    const requestHeaders = { 'X-CSRF-Token': csrfToken, Accept: 'application/json' };
    if (documentFile || preparedPhotos.length || contributionPhoto) {
      // Multipart carries the untouched document and/or photograph files next
      // to the form fields.
      requestBody = new FormData();
      Object.keys(payload).forEach((key) => {
        const value = payload[key];
        requestBody.append(key, Array.isArray(value) ? JSON.stringify(value) : String(value));
      });
      if (documentFile) requestBody.append('document', documentFile, documentFile.name);
      if (contributionPhoto) requestBody.append('photo', contributionPhoto, contributionPhoto.name);
      preparedPhotos.forEach((blob, index) => {
        requestBody.append('images', blob, 'photograph-' + (index + 1) + '.webp');
      });
    } else {
      requestHeaders['Content-Type'] = 'application/json';
      requestBody = JSON.stringify(payload);
    }
    try {
      const response = await fetch('/api/contributions', {
        method: 'POST',
        credentials: 'same-origin',
        headers: requestHeaders,
        body: requestBody,
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.error || 'That did not go through. Please try again.');
      form.reset();
      clearDocument();
      syncContributionType();
      updateStoryCounter();
      updateAttribution();
      photos.forEach((photo) => URL.revokeObjectURL(photo.url));
      photos.splice(0, photos.length);
      writePaths();
      renderPhotos();
      clearDraft();
      say(photoStatus, '');
      say(status, 'Received. The archive desk will read it — thank you.');
      document.dispatchEvent(new CustomEvent('satisar:contribution-submitted'));
    } catch (error) {
      say(status, error.message || 'That did not go through. Please try again.', true);
    } finally {
      if (submit) submit.disabled = false;
      if (submitLabel) submitLabel.textContent = 'Submit for review';
    }
  });
})();
