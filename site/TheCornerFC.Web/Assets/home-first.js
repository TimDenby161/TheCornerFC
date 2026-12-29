// Home is for someone new. Once it has been closed on this device, the bare address opens the
// matches; a link from one of the site's own pages (the site's name in the menu) still opens Home.
try {
	if (localStorage.getItem('fc.homeClosed') === '1' && !document.referrer.startsWith(location.origin + '/')) location.replace('/matches');
} catch { /* storage blocked: Home shows */ }
