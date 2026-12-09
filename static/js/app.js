document.addEventListener("DOMContentLoaded", () => {
  const menuButton = document.querySelector(".menu-toggle");
  const sidebar = document.querySelector(".sidebar");

  menuButton?.addEventListener("click", () => {
    const isOpen = sidebar.classList.toggle("open");
    menuButton.setAttribute("aria-expanded", String(isOpen));
    menuButton.setAttribute("aria-label", isOpen ? "Close navigation" : "Open navigation");
  });

  sidebar?.querySelectorAll(".nav-link").forEach((link) => {
    link.addEventListener("click", () => {
      sidebar.classList.remove("open");
      menuButton?.setAttribute("aria-expanded", "false");
    });
  });

  document.querySelectorAll(".flash-close").forEach((button) => {
    button.addEventListener("click", () => button.closest(".flash")?.remove());
  });

  const fileInput = document.querySelector("#image-upload");
  const uploadZone = document.querySelector(".upload-zone");
  const previewWrap = document.querySelector(".preview-wrap");
  const preview = document.querySelector(".image-preview");
  const removeButton = document.querySelector(".remove-image");
  let previewUrl = null;
  const allowedTypes = ["image/png", "image/jpeg", "image/gif", "image/webp"];
  const maxFileSize = 5 * 1024 * 1024;

  function showFile(file) {
    if (!file) return;
    if (!allowedTypes.includes(file.type)) {
      fileInput.setCustomValidity("Choose a PNG, JPG, GIF, or WEBP image.");
      fileInput.reportValidity();
      fileInput.setCustomValidity("");
      fileInput.value = "";
      return;
    }
    if (file.size > maxFileSize) {
      fileInput.setCustomValidity("Choose an image under 5 MB.");
      fileInput.reportValidity();
      fileInput.setCustomValidity("");
      fileInput.value = "";
      return;
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(file);
    preview.src = previewUrl;
    previewWrap.hidden = false;
    uploadZone.classList.add("has-preview");
  }

  fileInput?.addEventListener("change", () => showFile(fileInput.files[0]));
  removeButton?.addEventListener("click", (event) => {
    event.preventDefault();
    fileInput.value = "";
    preview.removeAttribute("src");
    previewWrap.hidden = true;
    uploadZone.classList.remove("has-preview");
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  });

  uploadZone?.addEventListener("dragover", (event) => {
    event.preventDefault();
    uploadZone.classList.add("dragover");
  });
  uploadZone?.addEventListener("dragleave", () => uploadZone.classList.remove("dragover"));
  uploadZone?.addEventListener("drop", (event) => {
    event.preventDefault();
    uploadZone.classList.remove("dragover");
    const [file] = event.dataTransfer.files;
    if (!file) return;
    const transfer = new DataTransfer();
    transfer.items.add(file);
    fileInput.files = transfer.files;
    showFile(file);
  });

  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!form.reportValidity()) {
        event.preventDefault();
        return;
      }
      const submitButton = form.querySelector("button[type='submit']");
      if (submitButton && !form.classList.contains("status-form")) {
        submitButton.disabled = true;
        submitButton.dataset.originalText = submitButton.textContent;
        submitButton.textContent = "Sending…";
      }
    });
  });
});
