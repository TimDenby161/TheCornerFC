// A name that doesn't fit its box on the smaller pitch shrinks half a pixel at a time, to FIT_MIN at
// the least, so every name shows in full (owner 2026-12-14); sizes set through the style object,
// which the page's security policy allows (no style attributes in the markup)
export const FIT_MIN = 7;
export function fitNames(root: HTMLElement) {
	for (const el of root.querySelectorAll<HTMLElement>('.sp-name')) {
		el.style.removeProperty('font-size');
		let size = parseFloat(getComputedStyle(el).fontSize);
		while (el.scrollWidth > el.clientWidth + 0.5 && size > FIT_MIN) { size -= 0.5; el.style.fontSize = `${size}px`; }
	}
}

// The pitches the server draws whole (a finished match's elevens): fitted now and when they resize
export function fitDrawnPitches() {
	for (const el of document.querySelectorAll<HTMLElement>('.sp-pitch[data-fit]')) new ResizeObserver(() => fitNames(el)).observe(el);
}
