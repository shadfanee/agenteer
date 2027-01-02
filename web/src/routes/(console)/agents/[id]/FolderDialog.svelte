<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { changeFolder, type Agent } from '#lib/host.svelte.js';

	let { agent, open = $bindable() }: { agent: Agent; open: boolean } = $props();

	let folder = $state('');
	let problem = $state('');
	let isSaving = $state(false);
	let wasOpen = false;

	// Starts with what is saved each time it opens.
	$effect(() => {
		if (open === wasOpen) return;
		wasOpen = open;
		folder = agent.program?.folder ?? '';
		problem = '';
	});

	async function save(event: SubmitEvent) {
		event.preventDefault();
		isSaving = true;
		try {
			await changeFolder(agent.id, folder);
			toast.success('Folder saved');
			open = false;
		} catch (error) {
			problem = error instanceof Error ? error.message : "That didn't work.";
		}
		isSaving = false;
	}
</script>

<Dialog.Root bind:open>
	<Dialog.Content class="sm:max-w-md">
		<Dialog.Header><Dialog.Title>Change {agent.name}'s folder</Dialog.Title></Dialog.Header>
		<Dialog.Description class="sr-only">Where the agent works on its computer.</Dialog.Description>
		<form onsubmit={save} class="grid gap-4 text-sm">
			<div class="grid gap-1.5">
				<Label for="folder" class="font-normal">Folder</Label>
				<Input
					id="folder"
					required
					maxlength={1000}
					autocomplete="off"
					autocapitalize="none"
					spellcheck={false}
					placeholder="~/projects/website"
					bind:value={folder}
					aria-describedby="folder-hint"
				/>
				<p id="folder-hint" class="text-xs text-muted-foreground">
					One that's already on {agent.program?.computer || 'its computer'}. Chats go on, but the agent only knows what was said in them.
				</p>
			</div>
			<p aria-live="polite" class="text-xs text-destructive empty:hidden">{problem}</p>
			<Dialog.Footer>
				<Button variant="outline" onclick={() => (open = false)}>Cancel</Button>
				<Button type="submit" disabled={isSaving}>Save</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
