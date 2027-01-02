<script lang="ts">
	import type { Snippet } from 'svelte';
	import ProgramFields from './ProgramFields.svelte';
	import WebAddressFields from './WebAddressFields.svelte';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import type { Connection, Details } from '#lib/host.svelte.js';

	interface Props {
		name?: string;
		/** Whether to ask how the agent is reached. Only when it's being set up. */
		asksConnection?: boolean;
		save: (name: string, connection: Connection, details?: Details) => Promise<unknown>;
		/** The buttons under the fields. */
		children: Snippet<[isSaving: boolean]>;
	}

	let { name = '', asksConnection = false, save, children }: Props = $props();

	const connections: { value: Connection; title: string; description: string }[] = [
		{ value: 'program', title: 'On a computer', description: 'An agent you have installed, such as Claude Code. Opens a new one for your chats.' },
		{ value: 'address', title: 'Web address', description: 'A model that follows OpenAI\'s API, such as in Ollama or llama-swap. It chats, without tools.' },
		{ value: 'pretend', title: 'Pretend agent', description: 'Built in. Answers with made-up text, for trying things out.' }
	];

	// Edited as a copy, so nothing changes until it's saved.
	// svelte-ignore state_referenced_locally
	let draft = $state(name);
	let problem = $state('');
	let connection = $state<Connection>('program');
	let url = $state('');
	let model = $state('');
	let key = $state('');
	let computer = $state('');
	let program = $state('');
	let folder = $state('');
	let isSaving = $state(false);

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (!draft.trim()) {
			problem = 'Enter a name.';
			return;
		}
		if (asksConnection && connection === 'program' && !program) {
			problem = 'Choose an agent.';
			return;
		}
		const details = { address: { settings: { url, model, key } }, program: { program: { computer, program, folder } }, pretend: {} };
		isSaving = true;
		try {
			await save(draft.trim(), connection, details[connection]);
		} catch (error) {
			problem = error instanceof Error ? error.message : "That didn't work.";
		}
		isSaving = false;
	}
</script>

<form onsubmit={submit} class="grid min-w-0 grid-cols-1 gap-4 text-sm">
	<div class="grid gap-1.5">
		<Label for="agent-name" class="font-normal">Name</Label>
		<Input
			id="agent-name"
			required
			maxlength={60}
			autocomplete="off"
			bind:value={draft}
			oninput={() => (problem = '')}
			aria-describedby="agent-form-problem"
		/>
	</div>

	{#if asksConnection}
		<fieldset>
			<legend class="mb-1.5">Connection</legend>
			<div class="divide-y rounded-lg border">
				{#each connections as { value, title, description } (value)}
					<label class="flex cursor-pointer gap-3 px-3 py-2.5">
						<input type="radio" name="connection" {value} bind:group={connection} class="mt-0.5 size-4 shrink-0 accent-primary" />
						<span>
							{title}
							<span class="block text-xs text-muted-foreground">{description}</span>
						</span>
					</label>
				{/each}
			</div>
		</fieldset>
		{#if connection === 'address'}
			<WebAddressFields bind:url bind:model bind:key />
		{:else if connection === 'program'}
			<ProgramFields bind:computer bind:program bind:folder onchoose={(name) => (draft ||= name)} />
		{/if}
	{/if}

	<p id="agent-form-problem" aria-live="polite" class="text-xs text-destructive empty:hidden">{problem}</p>

	{@render children(isSaving)}
</form>
