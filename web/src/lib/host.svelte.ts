// Everything the console shows, kept up to date with the server, and the requests that change it.

import { leave } from '#lib/session.js';

/** The states an agent can report, as named in docs/protocol.md. */
export type AgentState = 'ready' | 'waking' | 'asleep' | 'offline' | 'unknown';
export type Connection = 'pretend' | 'address' | 'program';

/** How a model at a web address is reached. */
export interface WebAddress {
	url: string;
	model: string;
	/** Left out to keep the saved one. The server never sends it back. */
	key?: string;
}

/** An agent that a connector opens on its computer. */
export interface ProgramChoice {
	/** The computer's ID. */
	computer: string;
	program: string;
	folder: string;
}

/** What a new agent needs, besides its name. Only the one for its connection is used. */
export interface Details {
	settings?: WebAddress;
	program?: ProgramChoice;
}

/** A computer that was linked with a connector. */
export interface Computer {
	id: string;
	name: string;
	ip: string;
	lastConnected: Date;
	isOnline: boolean;
	/** The agents on it. Empty while it's offline. */
	programs: {
		id: string;
		name: string;
		/** Why it can't be opened yet. Empty if it can. */
		problem: string;
		/** What to type on that computer to solve the problem. Can be empty. */
		command: string;
		/** Whether the connector can solve the problem by itself. */
		can_set_up: boolean;
		is_setting_up: boolean;
	}[];
}

export interface Agent {
	id: string;
	name: string;
	connection: Connection;
	/** Only for an agent with a web address. */
	settings: { url: string; model: string; hasKey: boolean } | null;
	/** Only for an agent that a connector opens. `computer` is a name, and empty if it was removed. */
	program: { computer: string; program: string; folder: string } | null;
	/** Whether it was started. It can still be offline then, if it can't be reached. */
	isOn: boolean;
	state: AgentState;
	/** Why it can't be reached. Empty if it can, or if it's off. */
	problem: string;
	/** What devices use to reach it. It stays the same if the name changes. */
	address: string;
	hasPassword: boolean;
	/** Different for every photo. Missing if there is none. */
	photoId: string | null;
	/** The reply it's writing right now, if any. */
	reply: { chat: string; device: string; started: Date } | null;
}

/** A device that was added to one agent. A phone with two agents is listed once for each. */
export interface Device {
	id: string;
	agentId: string;
	/** What the app calls the device. */
	name: string;
	/** Where it last connected from. Empty if it hasn't since the server began keeping this. */
	ip: string;
	added: Date;
	lastConnected: Date;
	isOnline: boolean;
}

/** What an event is about. */
export type LogKind = 'agent' | 'device' | 'security';

export interface LogEntry {
	id: number;
	date: Date;
	text: string;
	/** More about it, such as why. Can be empty. */
	detail: string;
	/** Missing if it isn't about one agent. */
	agentId: string | null;
	kind: LogKind;
}

export interface LogFilter {
	agentId?: string;
	kind?: LogKind;
	search?: string;
}

export interface LogPage {
	entries: LogEntry[];
	/** How many match the filter, on all pages. */
	total: number;
	perPage: number;
}

export const connectionTitles: Record<Connection, string> = { pretend: 'Pretend agent', address: 'Web address', program: 'On a computer' };

export const agents = $state<Agent[]>([]);
export const computers = $state<Computer[]>([]);
export const devices = $state<Device[]>([]);
/** Only the latest few, newest first. `loadLogs` gets the rest. */
export const logs = $state<LogEntry[]>([]);
export const server = $state({ address: '', port: 0, allowsPasswords: true, isLoaded: false, isReachable: true });

export const isComputer = (device: Device) => /\b(i?mac|macbook)\b/i.test(device.name) && !/iphone|ipad/i.test(device.name);
export const photoOf = (agent: Agent) => agent.photoId && `/api/agents/${agent.id}/photo/${agent.photoId}`;

// Keeping up to date

const interval = 1000; // milliseconds
let shown = '';

/** Asks the server for the latest every second while the page is visible. Returns a function that stops it. */
export function keepUpToDate(): () => void {
	const update = () => void (document.visibilityState === 'visible' && refresh());
	update();
	const timer = setInterval(update, interval);
	document.addEventListener('visibilitychange', update);
	return () => {
		clearInterval(timer);
		document.removeEventListener('visibilitychange', update);
	};
}

let latestRequest = 0;

async function refresh() {
	const request = ++latestRequest;
	try {
		const response = await fetch('/api/state');
		if (response.status === 401) return leave(); // the session ended
		if (!response.ok) throw new Error();
		const text = await response.text();
		if (request !== latestRequest) return; // a newer answer is on its way
		server.isReachable = true;
		if (text === shown) return; // nothing changed, so nothing is drawn again
		shown = text;
		show(JSON.parse(text));
	} catch {
		if (request === latestRequest) server.isReachable = false;
	}
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function show(state: any) {
	const date = (text: string) => new Date(text);
	// eslint-disable-next-line @typescript-eslint/no-explicit-any
	const replace = <T,>(list: T[], next: any[], read: (item: any) => T) => list.splice(0, list.length, ...next.map(read));
	Object.assign(server, state.server, { isLoaded: true });
	replace(agents, state.agents, (agent) => ({
		...agent,
		reply: agent.reply && { ...agent.reply, started: date(agent.reply.started) }
	}));
	replace(devices, state.devices, (device) => ({
		...device,
		added: date(device.added),
		lastConnected: date(device.lastConnected)
	}));
	replace(computers, state.computers, (computer) => ({ ...computer, lastConnected: date(computer.lastConnected) }));
	replace(logs, state.logs, (entry) => ({ ...entry, date: date(entry.date) }));
}

/** One page of the logs that match the filter, newest first. The first page is 1. */
export async function loadLogs(page: number, { agentId, kind, search }: LogFilter): Promise<LogPage> {
	const query = new URLSearchParams({ page: String(page) });
	if (agentId) query.set('agent', agentId);
	if (kind) query.set('kind', kind);
	if (search) query.set('search', search);
	const response = await fetch(`/api/logs?${query}`);
	if (response.status === 401) leave();
	if (!response.ok) throw new Error();
	const { logs, total, perPage } = await response.json();
	return { entries: logs.map((entry: LogEntry) => ({ ...entry, date: new Date(entry.date) })), total, perPage };
}

// Changing things. Each throws an Error with a message for the user if it didn't work.

async function send(method: string, path: string, body?: unknown): Promise<Response> {
	let response: Response;
	try {
		const isFile = body instanceof Blob;
		response = await fetch(`/api${path}`, {
			method,
			body: body === undefined || isFile ? body : JSON.stringify(body),
			headers: body === undefined || isFile ? undefined : { 'Content-Type': 'application/json' }
		} as RequestInit);
	} catch {
		throw new Error("The server can't be reached.");
	}
	if (response.status === 401) leave();
	if (!response.ok) {
		const problem = await response.json().catch(() => null);
		throw new Error(typeof problem?.detail === 'string' ? problem.detail : "That didn't work.");
	}
	await refresh();
	return response;
}

/** Returns the new agent's ID. */
export const addAgent = async (name: string, connection: Connection, details: Details = {}): Promise<string> =>
	(await (await send('POST', '/agents', { name, connection, ...details })).json()).id;
export const changeConnection = (id: string, settings: WebAddress) => send('PUT', `/agents/${id}/connection`, settings);
/** The names of the models a server has. Without a key, the one saved for the agent is used. */
export const findModels = async (url: string, key?: string, agentId?: string): Promise<string[]> =>
	(await send('POST', '/models', { url, key, agent_id: agentId })).json();
export const changeFolder = (id: string, folder: string) => send('PUT', `/agents/${id}/folder`, { folder });
export const renameAgent = (id: string, name: string) => send('PATCH', `/agents/${id}`, { name });
export const removeAgent = (id: string) => send('DELETE', `/agents/${id}`);
export const startAgent = (id: string) => send('POST', `/agents/${id}/start`);
export const stopAgent = (id: string) => send('POST', `/agents/${id}/stop`);
export const setPhoto = (id: string, photo: Blob) => send('PUT', `/agents/${id}/photo`, photo);
export const removePhoto = (id: string) => send('DELETE', `/agents/${id}/photo`);
export const setPassword = (id: string, password: string) => send('PUT', `/agents/${id}/password`, { password });
export const turnOffPassword = (id: string) => send('DELETE', `/agents/${id}/password`);
/** Has a computer download what an agent on it needs. */
export const setUpProgram = (computerId: string, programId: string) =>
	send('POST', `/computers/${computerId}/programs/${programId}/setup`);
export const removeComputer = (id: string) => send('DELETE', `/computers/${id}`);
export const removeDevice = (id: string) => send('DELETE', `/devices/${id}`);
export const setAddress = (address: string) => send('PUT', '/server/address', { address });

/** Whether devices can be added with a password at all. If not, only invites work. */
export const allowPasswords = (allowed: boolean) => send('PUT', '/server/passwords', { allowed });

/** What links one computer, and how many seconds it lasts. */
/** What to paste on a computer to install the connector and link it, for each kind of system. */
export interface InstallLines {
	unix: string;
	windows: string;
}

export interface ComputerCode {
	code: string;
	/** In seconds. */
	lifetime: number;
	/** For the computer Agenteller runs on. Empty if the connector hasn't been built. */
	here: InstallLines | null;
	/** For all others. Also empty if the server has no address yet that they could reach. */
	elsewhere: InstallLines | null;
}

export async function createComputerCode(): Promise<ComputerCode> {
	return (await send('POST', '/computers/codes')).json();
}

/** The text for a QR code that adds one device, and how many seconds it lasts. */
export async function createInvite(agentId: string): Promise<{ token: string; lifetime: number }> {
	return (await send('POST', `/agents/${agentId}/invites`)).json();
}
