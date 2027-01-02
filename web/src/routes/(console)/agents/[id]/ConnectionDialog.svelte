<script lang="ts">
	import { toast } from 'svelte-sonner';
	import WebAddressFields from '../WebAddressFields.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { changeConnection, type Agent } from '#lib/host.svelte.js';

	let { agent, open = $bindable() }: { agent: Agent; open: boolean } = $props();

	let url = $state('');
	let model = $state('');
	let key = $state('');
	let removesKey = $state(false);
	let problem = $state('');
	let isSaving = $state(false);
	let wasOpen = false;

	// Starts with what is saved each time it opens, and keeps nothing once it closes.
	$effect(() => {
		if (open === wasOpen) return;
		wasOpen = open;
		url = (open && agent.settings?.url) || '';
		model = (open && agent.settings?.model) || '';
		key = '';
		removesKey = false;
		problem = '';
	});

	async function save(event: SubmitEvent) {
		event.preventDefault();
		isSaving = true;
		try {
			await changeConnection(agent.id, { url, model, key: removesKey ? '' : key || undefined });
			toast.success('Connection saved');
			open = false;
		} catch (error) {
			problem = error instanceof Error ? error.message : "That didn't work.";
		}
		isSaving = false;
	}
</script>

<Dialog.Root bind:open>
	<Dialog.Content class="sm:max-w-md">
		<Dialog.Header><Dialog.Title>Change {agent.name}'s connection</Dialog.Title></Dialog.Header>
		<Dialog.Description class="sr-only">Where the model is and how to reach it.</Dialog.Description>
		<form onsubmit={save} class="grid gap-4 text-sm">
			<WebAddressFields bind:url bind:model bind:key hasKey={agent.settings?.hasKey && !removesKey} agentId={agent.id} />
			{#if agent.settings?.hasKey && !key}
				<label class="flex items-center gap-2">
					<input type="checkbox" bind:checked={removesKey} class="size-4 accent-primary" />
					Remove the saved API key
				</label>
			{/if}
			<p aria-live="polite" class="text-xs text-destructive empty:hidden">{problem}</p>
			<Dialog.Footer>
				<Button variant="outline" onclick={() => (open = false)}>Cancel</Button>
				<Button type="submit" disabled={isSaving}>Save</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
