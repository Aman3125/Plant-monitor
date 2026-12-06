// Turn an API error into one readable message
export function getErrorMessage(error) {
  if (typeof error.detail === "string") {
    return error.detail;
  } else if (Array.isArray(error.detail)) {
    return error.detail.map((err) => err.msg).join(". ");
  }
  return "An error occurred. Please try again.";
}

// Show a message in the green success popup
export function showSuccess(message) {
  document.getElementById("successMessage").textContent = message;
  return showModal("successModal");
}

// Show a message in the red error popup
export function showError(message) {
  document.getElementById("errorMessage").textContent = message;
  return showModal("errorModal");
}

// Show a Bootstrap modal by its id
export function showModal(modalId) {
  const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById(modalId));
  modal.show();
  return modal;
}

// Hide a Bootstrap modal by its id
export function hideModal(modalId) {
  const modal = bootstrap.Modal.getInstance(document.getElementById(modalId));
  if (modal) modal.hide();
}
