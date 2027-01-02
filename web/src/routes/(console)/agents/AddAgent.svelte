<script lang="ts">
	import AgentForm from './AgentForm.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { addAgent, type Connection, type Details } from '#lib/host.svelte.js';

	let { open = $bindable() }: { open: boolean } = $props();

	async function add(name: string, connection: Connection, details?: Details) {
		await addAgent(name, connection, details);
		open = false;
	}
</script>

<Dialog.Root bind:open>
	<Dialog.Content class="sm:max-w-md">
		<Dialog.Header><Dialog.Title>Set up an agent</Dialog.Title></Dialog.Header>
		<Dialog.Description class="sr-only">Give the agent a name and choose how to reach it.</Dialog.Description>
		<AgentForm asksConnection save={add}>
			{#snippet children(isSaving)}
				<Dialog.Footer>
					<Button variant="outline" onclick={() => (open = false)}>Cancel</Button>
					<Button type="submit" disabled={isSaving}>Add agent</Button>
				</Dialog.Footer>
			{/snippet}
		</AgentForm>
	</Dialog.Content>
</Dialog.Root>
