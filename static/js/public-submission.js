document.getElementById('sendForm').addEventListener('submit', async function (event) {
  event.preventDefault();
  const button = document.getElementById('submit-btn');
  if (button.disabled || !$(this).parsley().validate()) return;

  const label = button.innerHTML;
  const loading = $('#loadingIndicator');
  const fallback = 'Unable to send the form. Please try again.';
  button.disabled = true;
  button.textContent = 'Sending...';
  loading.show();

  try {
    const response = await fetch(this.action, {
      method: 'POST',
      headers: { 'X-Requested-With': 'XMLHttpRequest' },
      body: new FormData(this),
    });
    const result = await response.json();
    if (!response.ok || !result.success) {
      swal('Unable to submit', result.message || fallback, 'error');
      return;
    }
    swal('Form Sent!', 'Your form has been sent successfully.', 'success');
    setTimeout(() => location.reload(), 2000);
  } catch {
    swal('Unable to submit', fallback, 'error');
  } finally {
    loading.hide();
    button.innerHTML = label;
    button.disabled = false;
  }
});
