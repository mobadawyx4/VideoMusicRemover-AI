(function () {
  "use strict";

  function legacyCopy(text) {
    return new Promise(function (resolve, reject) {
      var textarea = document.createElement("textarea");
      textarea.value = text;
      textarea.setAttribute("readonly", "");
      textarea.className = "visually-hidden-copy";
      document.body.appendChild(textarea);
      textarea.select();
      try {
        var ok = document.execCommand("copy");
        document.body.removeChild(textarea);
        if (ok) {
          resolve();
        } else {
          reject(new Error("Copy command was rejected"));
        }
      } catch (error) {
        document.body.removeChild(textarea);
        reject(error);
      }
    });
  }

  function copyText(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(text).catch(function () {
        return legacyCopy(text);
      });
    }
    return legacyCopy(text);
  }

  var copyButtons = document.querySelectorAll(".copy-btn[data-copy-target]");
  copyButtons.forEach(function (button) {
    var originalLabel = button.textContent;
    var resetTimer = null;

    button.addEventListener("click", function () {
      var targetId = button.getAttribute("data-copy-target");
      var target = targetId ? document.getElementById(targetId) : null;
      if (!target) {
        return;
      }

      copyText(target.textContent.trim()).then(
        function () {
          button.textContent = "Copied!";
          if (resetTimer) {
            window.clearTimeout(resetTimer);
          }
          resetTimer = window.setTimeout(function () {
            button.textContent = originalLabel;
          }, 2000);
        },
        function () {
          button.textContent = "Copy failed";
          if (resetTimer) {
            window.clearTimeout(resetTimer);
          }
          resetTimer = window.setTimeout(function () {
            button.textContent = originalLabel;
          }, 2500);
        }
      );
    });
  });
})();
