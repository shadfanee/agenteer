import { redirect } from '@sveltejs/kit';
import { session } from '#lib/session.js';

export function load() {
	if (!session.isSignedIn()) redirect(307, '/login/');
}
