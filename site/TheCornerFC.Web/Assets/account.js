// Subscribe: back from signing in or joining with a plan already picked, straight on to the checkout
// (AccountModel.Go; without this script the button is there to press)
(() => {
	const form = document.querySelector('#sub-form.go');
	if (!form) return;
	const b = document.getElementById('sub-start');
	if (b) b.textContent = 'Opening the checkout…';
	form.submit();
})();
