// A club's flat shirt, as the server draws it (Site/Shirts.cs, whose outline and patterns these are):
// `kit` is its fill, trim, pattern and the pattern's fill; plain grey where there is none
export type Parts = { outline: string; patterns: Record<string, string> };
export function Shirt({ kit = ['56605a', 'ffffff'], parts }: { kit?: string[]; parts?: Parts }) {
	const [fill, trim, pattern, patternFill] = kit;
	return !parts ? null : <svg className="kf" viewBox="0 0 48 42" aria-hidden="true" focusable="false">
		<path d={parts.outline} fill={'#' + fill}/>
		{pattern && <path d={parts.patterns[pattern]} fill={'#' + patternFill}/>}
		<path d={'M16 2.5Q24 14 32 2.5' + (pattern === 'sleeves' ? '' : 'M2.6 14.2L11.6 18.2M45.4 14.2L36.4 18.2')} fill="none" stroke={'#' + trim} strokeWidth="3"/>
		<path d={parts.outline} fill="none" stroke="#0d1410" strokeOpacity=".42" strokeWidth="1.5" strokeLinejoin="round"/>
	</svg>;
}
