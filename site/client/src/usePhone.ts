import { useEffect, useState } from 'react';

// Whether the page is on a phone, kept up as the window changes
export const PHONE = '(max-width: 640px)';
export function usePhone() {
	const query = () => typeof matchMedia === 'function' && matchMedia(PHONE).matches;
	const [phone, setPhone] = useState(query);
	useEffect(() => {
		if (typeof matchMedia !== 'function') return;
		const list = matchMedia(PHONE);
		const change = () => setPhone(list.matches);
		list.addEventListener('change', change);
		return () => list.removeEventListener('change', change);
	}, []);
	return phone;
}
