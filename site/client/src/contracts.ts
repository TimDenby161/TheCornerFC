// Capology player profiles, 18 December 2026. Each entry is for the named club only.
// Club ID, 30 June expiry year, estimated gross weekly GBP excluding bonuses, source slug.
const reports: Record<number, [number, number, number, string]> = {
	1100: [50, 2034, 525000, 'erling-haaland-36728'],
	1460: [42, 2030, 300000, 'bukayo-saka-37139'],
	2937: [42, 2031, 300000, 'declan-rice-36174'],
	37127: [42, 2028, 260000, 'martin-odegaard-36146'],
	22090: [42, 2030, 270000, 'william-saliba-36974'],
	19465: [42, 2028, 140000, 'david-raya-34957'],
	22224: [42, 2029, 180000, 'gabriel-magalhaes-35783'],
	978: [42, 2028, 280000, 'kai-havertz-36322'],
	631: [50, 2030, 300000, 'phil-foden-36674'],
	1485: [33, 2027, 320000, 'bruno-fernandes-34585'],
	290: [40, 2027, 350000, 'virgil-van-dijk-33427'],
	152982: [49, 2034, 220000, 'cole-palmer-37382'],
	19354: [42, 2027, 180000, 'ezri-konsa-35726'],
	127817: [42, 2031, 120000, 'piero-hincapie-37265'],
	18979: [42, 2030, 200000, 'viktor-gyokeres-35950'],
	10135: [42, 2030, 250000, 'bruno-guimaraes-35750'],
	38746: [42, 2031, 180000, 'jurrien-timber-37059'],
	161800: [42, 2031, 90000, 'christos-tzolis-37286'],
	157052: [42, 2029, 140000, 'riccardo-calafiori-37395'],
	47311: [42, 2028, 140000, 'mikel-merino-35238'],
	136723: [42, 2030, 160000, 'noni-madueke-37325'],
	47315: [42, 2030, 90000, 'martin-zubimendi-36193'],
	19959: [42, 2028, 150000, 'ben-white-35711'],
	19586: [42, 2029, 200000, 'eberechi-eze-35975'],
	333682: [42, 2030, 70000, 'cristhian-mosquera-38165'],
	313245: [42, 2030, 55000, 'myles-lewis-skelly-38986'],
	442044: [42, 2027, 45000, 'max-dowman-40178'],
	2273: [42, 2028, 60000, 'kepa-34610'],
};

export function contract(id: number, club: number | null) {
	const row = reports[id];
	if (!row || row[0] !== club) return;
	return { expiry: row[1] + '-06-30', wage: row[2], source: 'https://www.capology.com/player/' + row[3] + '/' };
}
