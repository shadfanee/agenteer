<!-- An agent's name. -->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';

	interface Props {
		name: string;
		save: (name: string) => Promise<unknown>;
		/** The buttons under the field. */
		children: Snippet<[isSaving: boolean]>;
	}

	let { name, save, children }: Props = $props();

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
			await save(draft.trim());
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
	<p id="agent-form-problem" aria-live="polite" class="text-xs text-destructive empty:hidden">{problem}</p>
	{@render children(isSaving)}
</form>
