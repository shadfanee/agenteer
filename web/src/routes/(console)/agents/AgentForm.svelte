<script lang="ts">
	import type { Snippet } from 'svelte';
	import WebAddressFields from './WebAddressFields.svelte';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import type { Connection, WebAddress } from '#lib/host.svelte.js';

	interface Props {
		name?: string;
		/** Whether to ask how the agent is reached. Only when it's being set up. */
		asksConnection?: boolean;
		save: (name: string, connection: Connection, settings?: WebAddress) => Promise<unknown>;
		/** The buttons under the fields. */
		children: Snippet<[isSaving: boolean]>;
	}

	let { name = '', asksConnection = false, save, children }: Props = $props();

	const connections: { value: Connection | 'program'; title: string; description: string; isPlanned?: boolean }[] = [
		{ value: 'pretend', title: 'Pretend agent', description: 'Built in. Answers with made-up text, for trying things out.' },
		{ value: 'address', title: 'Web address', description: 'A model that follows OpenAI\'s API, such as in Ollama or llama-swap. It chats, without tools.' },
		{ value: 'program', title: 'Program', description: 'Not available yet.', isPlanned: true }
	];

	// Edited as a copy, so nothing changes until it's saved.
	// svelte-ignore state_referenced_locally
	let draft = $state(name);
	let problem = $state('');
	let connection = $state<Connection>('pretend');
	let url = $state('');
	let model = $state('');
	let key = $state('');
	let isSaving = $state(false);

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (!draft.trim()) {
			problem = 'Enter a name.';
			return;
		}
		isSaving = true;
		try {
			await save(draft.trim(), connection, connection === 'address' ? { url, model, key } : undefined);
		} catch (error) {
			problem = error instanceof Error ? error.message : "That didn't work.";
		}
		isSaving = false;
	}
</script>

<form onsubmit={submit} class="grid gap-4 text-sm">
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
				{#each connections as { value, title, description, isPlanned } (value)}
					<label class={['flex gap-3 px-3 py-2.5', isPlanned ? 'opacity-50' : 'cursor-pointer']}>
						<input type="radio" name="connection" {value} bind:group={connection} disabled={isPlanned} class="mt-0.5 size-4 shrink-0 accent-primary" />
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
		{/if}
	{/if}

	<p id="agent-form-problem" aria-live="polite" class="text-xs text-destructive empty:hidden">{problem}</p>

	{@render children(isSaving)}
</form>
