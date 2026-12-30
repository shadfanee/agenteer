<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import type { Connection } from '#lib/host.svelte.js';

	interface Props {
		name?: string;
		/** Whether to ask how the agent is reached. Only when it's being set up. */
		asksConnection?: boolean;
		save: (name: string, connection: Connection) => Promise<unknown>;
		/** The buttons under the fields. */
		children: Snippet<[isSaving: boolean]>;
	}

	let { name = '', asksConnection = false, save, children }: Props = $props();

	const connections = [
		{ value: 'pretend', title: 'Pretend agent', description: 'Built in. Answers with made-up text, for trying things out.' },
		{ value: 'program', title: 'Program', description: 'Not available yet.', isPlanned: true },
		{ value: 'address', title: 'Web address', description: 'Not available yet.', isPlanned: true }
	];

	// Edited as a copy, so nothing changes until it's saved.
	// svelte-ignore state_referenced_locally
	let draft = $state(name);
	let problem = $state('');
	let isSaving = $state(false);

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (!draft.trim()) {
			problem = 'Enter a name.';
			return;
		}
		isSaving = true;
		try {
			await save(draft.trim(), 'pretend');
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
			aria-invalid={problem !== ''}
			aria-describedby="agent-name-problem"
		/>
		<p id="agent-name-problem" aria-live="polite" class="text-xs text-destructive empty:hidden">{problem}</p>
	</div>

	{#if asksConnection}
		<fieldset>
			<legend class="mb-1.5">Connection</legend>
			<div class="divide-y rounded-lg border">
				{#each connections as { value, title, description, isPlanned } (value)}
					<label class={['flex gap-3 px-3 py-2.5', isPlanned ? 'opacity-50' : 'cursor-pointer']}>
						<input type="radio" name="connection" {value} checked={!isPlanned} disabled={isPlanned} class="mt-0.5 size-4 shrink-0 accent-primary" />
						<span>
							{title}
							<span class="block text-xs text-muted-foreground">{description}</span>
						</span>
					</label>
				{/each}
			</div>
		</fieldset>
	{/if}

	{@render children(isSaving)}
</form>
