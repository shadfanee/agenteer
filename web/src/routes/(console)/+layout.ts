import { redirect } from '@sveltejs/kit';
import { getSession } from '#lib/session.js';

/** Only for showing the right page. The server itself refuses every request without a session. */
export async function load() {
	const session = await getSession();
	if (session && !session.isSignedIn) redirect(307, session.needsSetup ? '/setup/' : '/login/');
}
