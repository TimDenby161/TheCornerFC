// A player's reported contract, as the server sends it with his profile (the wage file stays on the
// server)
export type Contract = { club: number; expiry: string; wage: number; label: string; source: string };

export const moves = ['Keep', 'Renew', 'Buy', 'Sell', 'Loan out', 'Release'] as const;
export type Player = { skills?: Record<string, number> | null; estimate?: string; locked?: boolean; order?: number; cover?: string[]; id: number; name: string; position?: string | null; age?: number; born?: [number, number] | null; flag?: string | null; team?: number | null; from?: string; loanFrom?: string | null; loanParent?: number | null; loanTerm?: string | null; rating?: number | null; future?: (number | null)[] | null; contract?: Contract | null };
export type Change = { start?: number; move?: typeof moves[number]; position?: string; wage?: number | null; noWage?: boolean; expiry?: string; added?: Player };
export type Plan = Record<number, Change>;
