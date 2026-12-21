import reports from '../../../web/src/lib/contracts.json';

export function contract(id: number, club: number | null) {
	const row = reports[String(id) as keyof typeof reports];
	if (!row || row.club !== club) return;
	const source = 'slug' in row
		? { label: 'Capology', source: 'https://www.capology.com/player/' + row.slug + '/' }
		: { label: row.source, source: 'url' in row ? row.url : 'https://salarysport.com/football/league-two/chesterfield/' };
	return { expiry: row.expiry, wage: row.wage, ...source };
}

export function displayExpiry(value: string) {
	if (!value) return '—';
	const month = value.length === 7;
	const date = new Date(value + (month ? '-01' : '') + 'T00:00:00');
	return date.toLocaleDateString('en-GB', month ? { month: 'short', year: 'numeric' } : { dateStyle: 'medium' });
}
