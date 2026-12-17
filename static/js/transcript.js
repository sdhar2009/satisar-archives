/* Transcript intake for the keeper's desk.

   Paste or drop a transcript; speaker turns written as "Name: …" become
   paragraphs, the draft is saved locally as you type, and nothing is uploaded.
   It only ever fills the desk's text box — which is the one place a source text
   is allowed to live before the keeper edits it for publication. */
(function transcriptIntake() {
  var root = document.querySelector("[data-transcript-tools]");
  if (!root) return;

  var target = document.querySelector(root.dataset.transcriptTarget || "#public_text");
  var status = root.querySelector("[data-transcript-status]");
  var fileInput = root.querySelector("[data-transcript-file]");
  var draftKey = "satisar-transcript-draft:" + (root.dataset.transcriptKey || location.pathname);

  function say(message) {
    if (status) status.textContent = message;
  }

  if (target) {
    try {
      var saved = localStorage.getItem(draftKey);
      if (saved && !target.value.trim()) {
        target.value = saved;
        say("Restored the draft you were writing.");
      }
    } catch (error) { /* storage blocked */ }

    var timer = null;
    target.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        try { localStorage.setItem(draftKey, target.value); } catch (error) { /* ignore */ }
        say("Draft saved on this device.");
      }, 600);
    });
  }

  function tidy(text) {
    var lines = text.replace(/\r\n/g, "\n").split("\n");
    var turns = [];
    var current = null;
    lines.forEach(function (line) {
      var trimmed = line.trim();
      if (!trimmed) {
        if (current) current.body.push("");
        return;
      }
      var speaker = trimmed.match(/^([A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){0,3})\s*[:\u2014-]\s*(.+)$/);
      if (speaker) {
        current = { name: speaker[1], body: [speaker[2]] };
        turns.push(current);
      } else if (current) {
        current.body.push(trimmed);
      } else {
        current = { name: "", body: [trimmed] };
        turns.push(current);
      }
    });
    return turns.map(function (turn) {
      var body = turn.body.join(" ").replace(/\s+/g, " ").trim();
      return turn.name ? turn.name + ": " + body : body;
    }).join("\n\n");
  }

  root.addEventListener("click", function (event) {
    var button = event.target.closest("[data-transcript-tidy]");
    if (!button || !target) return;
    var before = target.value;
    if (!before.trim()) { say("Paste the transcript first."); return; }
    target.value = tidy(before);
    target.dispatchEvent(new Event("input", { bubbles: true }));
    var turns = (target.value.match(/\n\n/g) || []).length + 1;
    say("Split into " + turns + " speaker turn" + (turns === 1 ? "" : "s") + ".");
  });

  if (fileInput) {
    fileInput.addEventListener("change", function () {
      var file = fileInput.files && fileInput.files[0];
      if (!file || !target) return;
      if (file.size > 1024 * 1024) { say("That file is larger than 1 MB — paste the text instead."); return; }
      var reader = new FileReader();
      reader.onload = function () {
        target.value = tidy(String(reader.result || ""));
        target.dispatchEvent(new Event("input", { bubbles: true }));
        say("Read " + file.name + " into the field.");
      };
      reader.readAsText(file);
    });
  }
})();
