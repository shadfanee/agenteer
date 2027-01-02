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
		title: 'Agent on your computer',
		icon: Monitor,
		description: 'Use an agent you already have, such as Claude Code, from your phone. It keeps its settings, memory and sign-in.',
		facts: [
			{ label: 'Works with', text: 'Claude Code, and agents that support ACP' },
			{ label: 'Runs on', text: 'Linux, Mac or Windows: this computer, another one or a server' },
			{ label: 'Setup', text: 'Copy one line and paste it into a terminal, once for each computer' }
		]
	},
	{
		connection: 'address',
		title: 'AI model at a web address',
		icon: Globe,
		description: 'Chat with a model, such as one you run with Ollama. It can only talk. It has no tools and can’t open files.',
		facts: [
			{ label: 'Works with', text: "Ollama, llama-swap, OpenAI, and others with an API like OpenAI's" },
			{ label: 'Setup', text: 'Enter its address, and an API key if it needs one' }
		]
	},
	{
		connection: 'pretend',
		title: 'Pretend agent',
		icon: FlaskConical,
		description: 'Try the app before you connect a real agent. It answers with made-up text.',
		facts: [{ label: 'Setup', text: 'None' }]
	}
];
