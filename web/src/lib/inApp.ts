// A browser inside an app (X, Instagram, Facebook, LinkedIn, Snapchat, TikTok, Line, or Android's
// WebView), where Google refuses to sign anyone in (T-132). The same test as SignupDraft.InAppBrowser
// on the server: change the two together.
const IN_APP = /Twitter|FBAN|FBAV|FB_IAB|Instagram|LinkedInApp|Snapchat|musical_ly|TikTok|BytedanceWebview|\bLine\/|; wv\)/;
export const inAppBrowser = (ua: string | null | undefined): boolean => !!ua && IN_APP.test(ua);
export const GOOGLE_IN_APP = "Google sign-in doesn't work inside an app's browser. Use your email below, or open thecornerfc.com in Chrome or Safari.";
