// Setting up the admin, and signing in and out. The server decides who is signed in, with a cookie that code here can't read.

export interface Session {
	/** There is no admin yet. The server shows a code for creating one. */
	needsSetup: boolean;
	isSignedIn: boolean;
}

/** Returns null if the server can't be reached. */
export async function getSession(): Promise<Session | null> {
	try {
		const response = await fetch('/api/session');
		return response.ok ? await response.json() : null;
	} catch {
		return null;
	}
}

// Each throws an Error with a message for the user if it didn't work.

async function send(method: string, path: string, body?: unknown) {
	let response: Response;
	try {
		response = await fetch(`/api${path}`, {
			method,
			body: body && JSON.stringify(body),
			headers: body ? { 'Content-Type': 'application/json' } : undefined
		} as RequestInit);
	} catch {
		throw new Error("The server can't be reached.");
	}
	if (response.ok) return;
	const problem = await response.json().catch(() => null);
	throw new Error(typeof problem?.detail === 'string' ? problem.detail : "That didn't work.");
}

export const setUp = (code: string, username: string, password: string) => send('POST', '/setup', { code, username, password });
export const signIn = (username: string, password: string) => send('POST', '/session', { username, password });
export const signOut = () => send('DELETE', '/session');

/** Loads the page anew, so that nothing from the console stays in memory. */
export const leave = () => location.assign('/login/');
