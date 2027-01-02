// The ways to connect an agent, in the order the menu shows them. A new one needs an entry here and its fields in AddAgent.

import FlaskConical from '@lucide/svelte/icons/flask-conical';
import Globe from '@lucide/svelte/icons/globe';
import Monitor from '@lucide/svelte/icons/monitor';
import type { Component } from 'svelte';
import type { Connection } from '#lib/host.svelte.js';

export interface Way {
	connection: Connection;
	title: string;
	icon: Component;
	description: string;
	/** What helps to choose, such as what it works with. */
	facts: { label: string; text: string }[];
}

export const ways: Way[] = [
	{
		connection: 'program',
		title: 'Agent on a computer',
		icon: Monitor,
		description: 'Agenteller opens an agent you have installed, with its own settings, memory and sign-in.',
		facts: [
			{ label: 'Works with', text: 'Claude Code, Codex, Gemini CLI, Hermes, OpenClaw, OpenCode, and others that speak ACP' },
			{ label: 'Where', text: 'This computer, another one or a server, with Linux, Mac or Windows' },
			{ label: 'You need', text: 'To paste one line into a terminal there, once for each computer' }
		]
	},
	{
		connection: 'address',
		title: 'Model at a web address',
		icon: Globe,
		description: "A model behind an API that works like OpenAI's. It only chats: no tools, files or approvals.",
		facts: [
			{ label: 'Works with', text: 'Ollama, llama-swap, OpenAI and similar services' },
			{ label: 'You need', text: 'Its address, and an API key if the service asks for one' }
		]
	},
	{
		connection: 'pretend',
		title: 'Pretend agent',
		icon: FlaskConical,
		description: 'Built in. Answers with made-up text, to try the app before you connect a real agent.',
		facts: [{ label: 'You need', text: 'Nothing' }]
	}
];
