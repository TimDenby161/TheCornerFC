import { expect, it } from 'vitest';
import { ability } from './AddPlayer.tsx';

it('says his ability now and in the season he joins, and never invents one', () => {
	const haaland = { id: 1100, name: 'Haaland', rating: 91, future: [92, null, 94.5] };
	expect(ability(haaland, [2027, 2028, 2029], 2)).toBe('Ability 91.0, 2029: 94.5');
	expect(ability(haaland, [2027, 2028, 2029], 1)).toBe('Ability 91.0');
	expect(ability({ ...haaland, rating: null, locked: true, future: null }, [2027], 0)).toBe('Ability: subscribers');
});
