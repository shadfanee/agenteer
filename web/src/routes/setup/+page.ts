import { redirect } from '@sveltejs/kit';
import { getSession } from '#lib/session.js';

export async function load() {
	const session = await getSession();
	if (session && !session.needsSetup) redirect(307, '/login/');
}
