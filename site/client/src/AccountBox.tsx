import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { longDate } from '../../../web/src/lib/club.ts';
import { GOOGLE_IN_APP, inAppBrowser } from '../../../web/src/lib/inApp.ts';

// The account box (AccountBox.svelte and the layout's box): sign in with Google or an email and
// password, create an account, reset a password, and for a signed-in visitor their profile, signing
// out and deleting the account. It opens over the page from the menu's button and from any "What
// subscribers get" link; without this script those are links to the account page, where the same
// forms work on their own. Each form posts to the account page, asking for its answer as JSON.

type View = 'signin' | 'signup' | 'reset' | 'newpass' | 'note' | 'account' | 'delete' | 'subscribe';
type Sub = { paywall: boolean; subscriber: boolean; status: string | null; plan: string | null; renewsAt: string | null; ends: boolean } | null;
export type AccountProps = { user: { email: string } | null; sub: Sub; botCheck: string; pay: boolean; prices: { monthly: string; yearly: string; note?: string | null; yearlyMonth: string; yearlySave: string } };
type Answer = { type: 'success'; data: { done: string; note?: string } } | { type: 'failure'; data: { message: string } } | { type: 'redirect'; location: string };

const TITLES: Record<View, string> = {
	signin: 'Sign in', signup: 'Create an account', reset: 'Reset your password', newpass: 'Choose a new password',
	note: 'Check your email', account: 'Your profile', delete: 'Delete your account', subscribe: 'Subscribe'
};

// What a subscription adds, and what is free without one: the account page has the same words
// (AccountModel.Benefits, Free and Promise in Account.cshtml.cs): change the two together
const BENEFITS = ['Who starts', 'Predicted line-ups', 'Club Planner', 'The projected score', 'The key reasons', 'Projected tables', 'Every player ranked', 'Matches further ahead'];
const FREE = "Free without an account: the club ratings, the league tables, results, the model's record, the chances for every match in the next 7 days and each league's next round, the top 50 players with the top 10 of each league and position, and every club's squad with its contracts and wages.";
const PROMISE = 'Cancel whenever you like. Change your mind in the first 14 days and you get a full refund.';
// the free trial for an account that has never subscribed (AccountModel.Trial, Payments.TrialDays)
const TRIAL_DAYS = 7;
const TRIAL = `New subscribers get the first ${TRIAL_DAYS} days free, no card needed. Add a card before the ${TRIAL_DAYS} days are up to keep going; otherwise the trial simply ends and you pay nothing.`;
const NO_TRIAL = "This account has subscribed before, so the free trial doesn't apply: a new subscription is charged from the start.";
const STATUS: Record<string, string> = { past_due: 'payment due', trialing: 'free trial' };

// ---- The check that a visitor isn't a bot (Cloudflare Turnstile, BotCheck.svelte). Its script is
// asked for only when a form that needs it is first shown; the widget writes its answer into the
// form (cf-turnstile-response). An answer passes once: the box draws a fresh check after a failed try.
type Turnstile = { render: (el: HTMLElement, o: Record<string, unknown>) => string; remove: (id: string) => void };
let lib: Promise<Turnstile> | undefined;
const loadTurnstile = () => (lib ||= new Promise<Turnstile>((resolve, reject) => {
	const s = document.createElement('script');
	s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
	s.onload = () => resolve((window as unknown as { turnstile: Turnstile }).turnstile);
	s.onerror = () => { lib = undefined; s.remove(); reject(new Error('bot-check')); };
	document.head.append(s);
}));
function BotCheck({ sitekey, failed }: { sitekey: string; failed: (message: string) => void }) {
	const box = useRef<HTMLDivElement>(null);
	useEffect(() => {
		let id: string | undefined, gone = false;
		// (its usual box is 300px wide: on the smallest phones it draws its narrow one, which fits the form)
		loadTurnstile().then((t) => { if (!gone && box.current) id = t.render(box.current, { sitekey, size: matchMedia('(max-width: 359px)').matches ? 'compact' : 'normal' }); })
			.catch(() => failed("Couldn't load the check that you're not a bot. Check your connection, or try without a content blocker."));
		return () => { gone = true; if (id != null) (window as unknown as { turnstile?: Turnstile }).turnstile?.remove(id); };
	}, [sitekey, failed]);
	return <div id="account-botcheck" ref={box}></div>;
}

const GOOGLE = (
	<svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path fill="#4285F4" d="M17.64 9.2c0-.64-.06-1.25-.16-1.84H9v3.48h4.84a4.14 4.14 0 0 1-1.8 2.72v2.26h2.92c1.7-1.57 2.68-3.88 2.68-6.62z" /><path fill="#34A853" d="M9 18c2.43 0 4.47-.8 5.96-2.18l-2.92-2.26c-.8.54-1.84.86-3.04.86-2.34 0-4.33-1.58-5.04-3.71H.96v2.33A9 9 0 0 0 9 18z" /><path fill="#FBBC05" d="M3.96 10.71a5.41 5.41 0 0 1 0-3.42V4.96H.96a9 9 0 0 0 0 8.08l3-2.33z" /><path fill="#EA4335" d="M9 3.58c1.32 0 2.51.45 3.44 1.35l2.58-2.58A9 9 0 0 0 .96 4.96l3 2.33C4.67 5.16 6.66 3.58 9 3.58z" /></svg>
);

export function AccountBox({ user, sub, botCheck, pay, prices, start, plans, onview, onclose }: AccountProps & { start: View | null; plans?: boolean; onview: (title: string) => void; onclose: () => void }) {
	const [asked, setAsked] = useState<View>(start || 'signin');
	const [msg, setMsg] = useState({ text: '', bad: false });
	const [note, setNote] = useState('');
	const [busy, setBusy] = useState(false);
	const [check, setCheck] = useState(0); // a new number draws a fresh bot check
	const [who, setWho] = useState(user);
	// on the way to subscribing: signing in or creating an account from the Subscribe view comes back
	// to that view, with the plans to pick from, not to the page under the box
	const [then, setThen] = useState(!!plans);
	// what is shown: a signed-in visitor sees their profile unless choosing a password or deleting
	const view: View = asked === 'subscribe' ? 'subscribe' : asked === 'note' ? 'note'
		: !who ? (asked === 'delete' || asked === 'account' ? 'signin' : asked)
		: asked === 'newpass' || asked === 'delete' ? asked : 'account';
	useEffect(() => onview(TITLES[view]), [view, onview]);
	const go = (to: View) => { setAsked(to); setMsg({ text: '', bad: false }); };
	const failed = useRef((text: string) => setMsg({ text, bad: true })).current;
	const here = location.pathname === '/account' ? '/' : location.pathname + location.search;
	const SUBSCRIBE = '/account?view=subscribe';

	// a form's answer, back in the box
	async function sent(e: FormEvent<HTMLFormElement>, handler: string) {
		e.preventDefault();
		const form = e.currentTarget, data = new FormData(form, (e.nativeEvent as SubmitEvent).submitter);
		setBusy(true); setMsg({ text: '', bad: false });
		let a: Answer | null = null;
		try {
			const r = await fetch(`/account?/${handler}`, { method: 'POST', body: data, headers: { accept: 'application/json' } });
			a = await r.json();
		} catch { a = null; }
		setBusy(false);
		if (!a) { setCheck((c) => c + 1); setMsg({ text: 'Something went wrong. Try again in a moment.', bad: true }); return; }
		if (a.type === 'redirect') { location.href = a.location; return; } // on to Google, or to Stripe
		if (a.type === 'failure') { setCheck((c) => c + 1); setMsg({ text: a.data.message || 'Something went wrong. Try again in a moment.', bad: true }); return; }
		const done = a.data.done;
		if (done === 'note') { setNote(a.data.note || ''); setAsked('note'); return; }
		if (done === 'newpass') { setAsked('account'); setMsg({ text: 'Your password has been changed.', bad: false }); return; }
		if (done === 'erased') {
			setWho(null); setAsked('signin'); setMsg({ text: 'Your account has been deleted.', bad: false });
			// the menu's button is Sign in again; the page under it is redrawn signed out once the box closes
			const label = document.getElementById('account-label');
			if (label) label.textContent = 'Sign in';
			document.querySelector('.account-btn')?.classList.remove('is-profile');
			return;
		}
		// who is signed in has changed: the page is drawn again, as them (or, on the way to
		// subscribing, the plans are shown)
		onclose();
		if (done === 'signin' && then) location.href = SUBSCRIBE; else location.reload();
	}

	const field = (name: string, label: string, type: string, autocomplete: string, min?: number) =>
		<label>{label}<input type={type} name={name} className="table-search" autoComplete={autocomplete} required minLength={min} /></label>;
	const link = (to: View, label: string) => <button type="button" className="link-btn" onClick={() => go(to)}>{label}</button>;
	// (inside an app's browser Google refuses to sign anyone in: say so instead, T-132)
	const google = (back: string) => inAppBrowser(navigator.userAgent) ? <p className="stats-note" id="account-inapp">{GOOGLE_IN_APP}</p> : (
		<>
			<form method="post" action="/account?/google" onSubmit={(e) => sent(e, 'google')}>
				<input type="hidden" name="back" value={back} />
				<button type="submit" className="google-btn" disabled={busy}>{GOOGLE}<span>Continue with Google</span></button>
			</form>
			<div className="account-or">or</div>
		</>
	);
	const bot = <BotCheck key={check} sitekey={botCheck} failed={failed} />;
	const after = then && <input type="hidden" name="then" value="subscribe" />;
	const onward = (to: View, label: string) => <button type="button" className="link-btn" onClick={() => { setThen(true); go(to); }}>{label}</button>;
	const form = (handler: string, children: ReactNode, cls = 'account-form') =>
		<form className={cls || undefined} method="post" action={`/account?/${handler}`} onSubmit={(e) => sent(e, handler)}>{children}</form>;

	let body: ReactNode = null;
	if (view === 'signin') body = <>
		{then && <p className="account-text">Sign in, then choose your plan.</p>}
		{google(then ? SUBSCRIBE : here)}
		{form('signin', <>{after}{field('email', 'Email', 'email', 'username')}{field('password', 'Password', 'password', 'current-password')}{bot}<button type="submit" className="mt-btn" disabled={busy}>Sign in</button></>)}
		<div className="account-links">{link('signup', 'Create an account')}{link('reset', 'Forgotten your password?')}</div>
	</>;
	else if (view === 'signup') body = <>
		{then && <p className="account-text">Create an account, then choose your plan.</p>}
		{google(then ? SUBSCRIBE : here)}
		{form('signup', <>{after}{field('email', 'Email', 'email', 'email')}{field('password', 'Password (8 characters or more)', 'password', 'new-password', 8)}
			{/* the round email (T-116): unticked, and sent only if ticked here or said yes to later */}
			<label className="account-check"><input type="checkbox" name="weekly" value="yes" id="signup-weekly" /> Email me before each Premier League round: a Beat the Model reminder and how I did. Unsubscribe any time.</label>
			{/* the site news (T-127): unticked, its own consent, separate from the round email's */}
			<label className="account-check"><input type="checkbox" name="news" value="yes" id="signup-news" /> Email me site news: new features and tips, about once a month. Unsubscribe any time.</label>
			{bot}<button type="submit" className="mt-btn" disabled={busy}>Create account</button></>)}
		<div className="stats-note">By creating an account you agree to the <a href="/terms">terms of use</a> and the <a href="/privacy">privacy notice</a>.</div>
		<div className="account-links">{link('signin', 'Already have an account? Sign in')}</div>
	</>;
	else if (view === 'reset') body = <>
		<p className="account-text">Enter your email and we'll send you a link to choose a new password.</p>
		{form('reset', <>{field('email', 'Email', 'email', 'username')}{bot}<button type="submit" className="mt-btn" disabled={busy}>Send the link</button></>)}
		<div className="account-links">{link('signin', 'Back to sign in')}</div>
	</>;
	else if (view === 'newpass') body = form('newpass', <>{field('password', 'New password (8 characters or more)', 'password', 'new-password', 8)}<button type="submit" className="mt-btn" disabled={busy}>Save password</button></>);
	else if (view === 'note') body = <><p className="account-text">{note}</p><div className="account-links">{link('signin', 'Back to sign in')}</div></>;
	else if (view === 'subscribe') {
		// a plan: a button on to the checkout for a signed-in visitor, the same card to read for anyone else
		const plan = (value: 'yearly' | 'monthly') => {
			const yearly = value === 'yearly';
			const inside = <>
				<span className="sub-plan-name">{yearly ? 'Yearly' : 'Monthly'}{yearly && <i>Save {prices.yearlySave}</i>}</span>
				<b>{yearly ? prices.yearly : prices.monthly}</b>
				<span className="sub-plan-sub">{yearly ? `Works out at ${prices.yearlyMonth}` : 'Paid a month at a time'}</span>
				{who && <span className="sub-plan-go">Choose {value}</span>}
			</>;
			const cls = `sub-plan${yearly ? ' sub-plan-best' : ''}`;
			return who ? <button type="submit" name="plan" value={value} className={cls} disabled={busy}>{inside}</button> : <div className={cls}>{inside}</div>;
		};
		// what it adds first, then the plans, then the way on; what is free comes last
		body = <>
			<p className="sub-title">The whole prediction. <em>Before kick-off.</em></p>
			<p className="account-text">Everyone gets the model's chance of a win, a draw and a defeat for the next 7 days, and for each league's next round when it's further off. Subscribers get everything behind it, for every match:</p>
			<ul className="sub-list">{BENEFITS.map((b) => <li key={b}>{b}</li>)}</ul>
			<p className="account-text sub-example"><a className="link-btn" href="/match/example" rel="nofollow">See an example match</a></p>
			{!pay ? <p className="account-text"><b>Subscriptions are coming soon.</b> Until then, everything listed as free below is here for everyone, with no account needed.</p>
				: sub?.subscriber ? <p className="account-text"><b>This account is subscribed.</b></p>
				: <>
					{!sub?.status ? <p className="account-text sub-trial"><b>{TRIAL}</b></p> : <p className="account-text sub-trial">{NO_TRIAL}</p>}
					{who ? form('subscribe', <>{plan('yearly')}{plan('monthly')}</>, 'account-plans') : <div className="account-plans">{plan('yearly')}{plan('monthly')}</div>}
					{prices.note && <p className="account-text sub-note">{prices.note}</p>}
					{!who && <>
						{/* the shortest way on: an account (Google is one press), then straight back to the plans */}
						<p className="account-text">Sign in or create an account, and you come straight back here to choose your plan.</p>
						{google(SUBSCRIBE)}
						<div className="account-links">{onward('signup', 'Create an account with an email')}{onward('signin', 'Sign in')}</div>
					</>}
					<p className="sub-trust">{PROMISE} Payment is taken by Stripe; this site never sees your card. <a href="/terms#subscriptions">Terms</a></p>
				</>}
			<p className="sub-free">{FREE}</p>
			{(who || !pay) && <div className="account-links">{link(who ? 'account' : 'signin', who ? 'Back to your account' : 'Sign in')}</div>}
		</>;
	}
	else if (view === 'account' && who) body = <>
		<p className="account-text">Signed in as <b>{who.email}</b></p>
		{sub?.paywall && (sub.subscriber
			? <>
				<p className="account-text">Subscription: <b>{sub.status ? (STATUS[sub.status] ?? sub.status) : 'active'}</b>{sub.plan ? ` (${sub.plan})` : ''}{sub.renewsAt ? ` · ${sub.ends ? 'ends' : sub.status === 'trialing' ? 'first payment' : 'renews'} ${longDate(sub.renewsAt.slice(0, 10))}` : ''}</p>
				{pay && sub.status && form('manage', <button type="submit" className="mt-btn account-out" disabled={busy}>Manage or cancel subscription</button>, '')}
			</>
			: <p className="account-text">No subscription on this account. {link('subscribe', 'What subscribers get')}</p>)}
		<a className="link-btn" href="/club-planner?change=true">Set my Club Planner club</a>
		<EmailSwitch />
		<NewsSwitch />
		{form('signout', <button type="submit" className="mt-btn account-out" disabled={busy}>Sign out</button>, '')}
		<div className="account-links">{link('delete', 'Delete account')}</div>
	</>;
	else if (view === 'delete' && who) body = <>
		<p className="account-text">This deletes your account (<b>{who.email}</b>) and its sign-in details for good. It can't be undone.</p>
		{form('erase', <button type="submit" className="mt-btn account-out account-danger" disabled={busy}>Delete my account</button>, '')}
		<div className="account-links">{link('account', 'Keep my account')}</div>
	</>;
	return <>{body}<div className={`stats-note${msg.bad ? ' bad' : ''}`} id="account-msg" role={msg.bad ? 'alert' : 'status'}>{msg.text}</div></>;
}

// The box over the page: its title, a close button, and the box. Closing it (the button, Escape, a
// click outside it) puts the focus back on the menu's button.
function AccountModal(props: AccountProps & { start: View | null; plans?: boolean; onclose: () => void }) {
	const [title, setTitle] = useState(TITLES[props.start || 'signin']);
	useEffect(() => {
		const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') props.onclose(); };
		addEventListener('keydown', esc);
		return () => removeEventListener('keydown', esc);
	}, [props]);
	return (
		<div className="modal-overlay" id="account-modal" onClick={(e) => { if (e.target === e.currentTarget) props.onclose(); }}>
			<div className={`modal-card${title === TITLES.subscribe ? ' modal-sub' : ''}`} role="dialog" aria-modal="true" aria-labelledby="account-title">
				<div className="modal-header">
					<div id="account-title">{title}</div>
					<button type="button" className="modal-close" aria-label="Close" onClick={props.onclose}>&times;</button>
				</div>
				<div id="account-body"><AccountBox {...props} onview={setTitle} /></div>
			</div>
		</div>
	);
}

// Opened by the menu's button (Sign in or Profile) and by any link to a view of the account page
// ("What subscribers get"); a click with a key held opens the page as usual, and on the account page
// itself the links do what they say
export function accountBox(holder: HTMLElement, props: AccountProps) {
	const root = createRoot(holder);
	const button = document.querySelector<HTMLElement>('.account-btn');
	const close = () => { root.render(null); button?.focus(); };
	const open = (start: View | null, plans = false) => {
		// (the menu closes first, on a phone)
		if (document.body.classList.contains('menu-open')) document.querySelector<HTMLElement>('.menu-btn')?.click();
		root.render(<AccountModal {...props} start={start} plans={plans} onclose={close} key={Date.now()} />);
	};
	document.addEventListener('click', (e) => {
		// (a link marked data-page opens the account page itself: Beat the Model's "Save my picks", whose
		// visits the owner's report counts, T-132)
		const a = (e.target as HTMLElement).closest<HTMLAnchorElement>('a.account-btn, a[href^="/account?view="]:not([data-page])');
		if (!a || location.pathname === '/account' || e.metaKey || e.ctrlKey || e.shiftKey) return;
		e.preventDefault();
		const asked = new URL(a.href).searchParams, view = asked.get('view');
		open(view && view in TITLES ? (view as View) : null, asked.get('then') === 'subscribe');
	});
}

// The site news's on/off switch (T-127), on the account view: its own consent, asked of /email/news
function NewsSwitch() {
	const [on, setOn] = useState<boolean | null>(null);
	const [msg, setMsg] = useState('');
	useEffect(() => {
		fetch('/email/news').then((r) => r.json()).then((r: { ok: boolean; news?: boolean }) => { if (r.ok) setOn(!!r.news); }).catch(() => {});
	}, []);
	if (on === null) return null;
	const change = async (news: boolean) => {
		setMsg('');
		try {
			const r = await (await fetch('/email/news', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ news }) })).json() as { ok: boolean; error?: string };
			if (!r.ok) { setMsg(r.error || "Couldn't save that just now."); return; }
			setOn(news);
		} catch { setMsg("Couldn't save that just now."); }
	};
	return <>
		<label className="account-check"><input type="checkbox" id="account-news" checked={on} onChange={(e) => void change(e.currentTarget.checked)} /> Email me site news: new features and tips, about once a month</label>
		{msg && <div className="stats-note bad" role="alert">{msg}</div>}
	</>;
}

// The round email's on/off switch (T-116), on the account view: asked of /email/prefs as the visitor
function EmailSwitch() {
	const [on, setOn] = useState<boolean | null>(null);
	const [msg, setMsg] = useState('');
	useEffect(() => {
		fetch('/email/prefs').then((r) => r.json()).then((r: { ok: boolean; weekly?: boolean }) => { if (r.ok) setOn(!!r.weekly); }).catch(() => {});
	}, []);
	if (on === null) return null;
	const change = async (weekly: boolean) => {
		setMsg('');
		try {
			const r = await (await fetch('/email/prefs', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ weekly }) })).json() as { ok: boolean; error?: string };
			if (!r.ok) { setMsg(r.error || "Couldn't save that just now."); return; }
			setOn(weekly);
		} catch { setMsg("Couldn't save that just now."); }
	};
	return <>
		<label className="account-check"><input type="checkbox" id="account-weekly" checked={on} onChange={(e) => void change(e.currentTarget.checked)} /> Email me before each Premier League round (Beat the Model)</label>
		{msg && <div className="stats-note bad" role="alert">{msg}</div>}
	</>;
}
