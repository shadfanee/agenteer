<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { setPassword, type Agent } from '#lib/host.svelte.js';

	let { agent, open = $bindable() }: { agent: Agent; open: boolean } = $props();

	const shortest = 12; // characters, as in docs/protocol.md

	let password = $state('');
	let isShown = $state(false);
	let problem = $state('');
	let isSaving = $state(false);

	// Nothing typed here is kept once the dialog closes.
	$effect(() => {
		if (open) return;
		password = '';
		isShown = false;
		problem = '';
	});

	/** 20 random characters, without ones that look alike. */
	function suggest() {
		const letters = 'abcdefghjkmnpqrstuvwxyz023456789'; // 32, so every one is equally likely
		const random = [...crypto.getRandomValues(new Uint8Array(20))].map((byte) => letters[byte % 32]).join('');
		password = random.match(/.{5}/g)!.join('-');
		isShown = true;
		problem = '';
	}

	async function save(event: SubmitEvent) {
		event.preventDefault();
		if (password.length < shortest) {
			problem = `Use at least ${shortest} characters.`;
			return;
		}
		isSaving = true;
		try {
			const done = agent.hasPassword ? 'Password changed' : 'Password set';
			await setPassword(agent.id, password);
			toast.success(done);
			open = false;
		} catch (error) {
			problem = error instanceof Error ? error.message : "That didn't work.";
		}
		isSaving = false;
	}
</script>

<Dialog.Root bind:open>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title>{agent.hasPassword ? `Change ${agent.name}'s password` : `Set a password for ${agent.name}`}</Dialog.Title>
		</Dialog.Header>
		<form onsubmit={save} class="grid gap-4">
			<Dialog.Description>
				Used in the app to add this agent. It works for no other agent.
			</Dialog.Description>
			<div class="grid gap-1.5">
				<Label for="device-password" class="font-normal">Password</Label>
				<div class="flex gap-2">
					<Input
						id="device-password"
						type={isShown ? 'text' : 'password'}
						autocomplete="new-password"
						spellcheck={false}
						bind:value={password}
						oninput={() => (problem = '')}
						aria-invalid={problem !== ''}
						aria-describedby="device-password-help"
					/>
					<Button variant="outline" aria-pressed={isShown} onclick={() => (isShown = !isShown)}>
						{isShown ? 'Hide' : 'Show'}
					</Button>
				</div>
				<p id="device-password-help" aria-live="polite" class={['text-xs', problem ? 'text-destructive' : 'text-muted-foreground']}>
					{problem || `At least ${shortest} characters. A suggested one is the safest, because nobody can guess it.`}
				</p>
			</div>
			<Dialog.Footer class="sm:justify-between">
				<Button variant="outline" onclick={suggest}>Suggest one</Button>
				<Button type="submit" disabled={isSaving}>Save</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
