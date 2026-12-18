import reports from '../../../web/src/lib/contracts.json';

// Capology, 18 December 2026. Estimated gross weekly GBP excluding bonuses.
export function contract(id: number, club: number | null) {
	const row = reports[String(id) as keyof typeof reports];
	if (!row || row.club !== club) return;
	return { expiry: row.expiry, wage: row.wage, source: 'https://www.capology.com/player/' + row.slug + '/' };
}
