// A player's reported contract, as the server sends it with his profile (the wage file stays on the
// server), when it is with this club.
export type Contract = { club: number; expiry: string; wage: number; label: string; source: string };

export function contract(row: Contract | null | undefined, club: number | null) {
	if (!row || row.club !== club) return;
	const { expiry, wage, label, source } = row;
	return { expiry, wage, label, source };
}

export function displayExpiry(value: string) {
	if (!value) return '—';
	const month = value.length === 7;
	const date = new Date(value + (month ? '-01' : '') + 'T00:00:00');
	return date.toLocaleDateString('en-GB', month ? { month: 'short', year: 'numeric' } : { dateStyle: 'medium' });
}
