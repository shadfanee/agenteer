<!-- First the ways to connect an agent, then what the chosen one needs. -->
<script lang="ts">
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { goto } from '$app/navigation';
	import ProgramFields from './ProgramFields.svelte';
	import WebAddressFields from './WebAddressFields.svelte';
	import { ways, type Way } from './ways.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { addAgent, server } from '#lib/host.svelte.js';

	let { open = $bindable() }: { open: boolean } = $props();

	let way = $state<Way | null>(null);
	let name = $state('');
	let url = $state('');
	let model = $state('');
	let key = $state('');
	let computer = $state('');
	let program = $state('');
	let folder = $state('');
	let problem = $state('');
	let isSaving = $state(false);

	/** An agent on a computer is chosen first, and the rest is asked after that. */
	const isReady = $derived(way?.connection !== 'program' || !!program);

	// Starts from the beginning each time it opens.
	$effect(() => {
		if (open) choose(null);
	});

	function choose(chosen: Way | null) {
		way = chosen;
		name = url = model = key = computer = program = folder = problem = '';
	}

	async function add(event: SubmitEvent) {
		event.preventDefault();
		if (!way) return;
		const details = { address: { settings: { url, model, key } }, program: { program: { computer, program, folder } }, pretend: {} };
		problem = '';
		isSaving = true;
		try {
			const id = await addAgent(name.trim(), way.connection, details[way.connection]);
			open = false;
			// Continues with the QR code, unless phones couldn't use it yet. The page says so then.
			await goto(`/agents/${id}/`, { state: { connectsDevice: !server.address.startsWith('localhost') } });
		} catch (error) {
			problem = error instanceof Error ? error.message : "That didn't work.";
		}
		isSaving = false;
	}
</script>

{#snippet nameField()}
	<div class="grid gap-1.5">
		<Label for="new-agent-name" class="font-normal">Name</Label>
		<Input id="new-agent-name" required maxlength={60} autocomplete="off" bind:value={name} aria-describedby="new-agent-name-hint" />
		<p id="new-agent-name-hint" class="text-xs text-muted-foreground">What the agent is called in the app.</p>
	</div>
{/snippet}

<Dialog.Root bind:open>
	<Dialog.Content class="max-h-[calc(100dvh-2rem)] grid-cols-1 overflow-y-auto sm:max-w-xl">
		<Dialog.Header><Dialog.Title>{way?.title ?? 'Add an agent'}</Dialog.Title></Dialog.Header>
		<Dialog.Description>{way?.description ?? 'How do you want to connect it?'}</Dialog.Description>
		{#if !way}
			<ul class="grid grid-cols-1 gap-3">
				{#each ways as option (option.connection)}
					<li>
						<button
							type="button"
							onclick={() => choose(option)}
							class="flex w-full items-start gap-3 rounded-lg border p-4 text-left outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
						>
							<option.icon class="mt-0.5 size-5 shrink-0" aria-hidden="true" />
							<span class="min-w-0 flex-1">
								<span class="font-medium">{option.title}</span>
								<span class="mt-0.5 block text-muted-foreground">{option.description}</span>
								<span class="mt-2 grid gap-1 text-xs">
									{#each option.facts as { label, text } (label)}
										<span class="grid sm:grid-cols-[5rem_1fr]"><span class="text-muted-foreground">{label}</span> <span>{text}</span></span>
									{/each}
								</span>
							</span>
							<ChevronRight class="size-4 shrink-0 self-center text-muted-foreground" aria-hidden="true" />
						</button>
					</li>
				{/each}
			</ul>
		{:else}
			<form onsubmit={add} class="grid min-w-0 grid-cols-1 gap-4 text-sm">
				{#if way.connection === 'program'}
					<ProgramFields bind:computer bind:program bind:folder onchoose={(chosen) => (name = chosen)} {nameField} />
				{:else}
					{@render nameField()}
					{#if way.connection === 'address'}<WebAddressFields bind:url bind:model bind:key />{/if}
				{/if}
				<p aria-live="polite" class="text-xs text-destructive empty:hidden">{problem}</p>
				<Dialog.Footer class="sm:justify-between">
					<Button variant="outline" onclick={() => choose(null)}><ArrowLeft />Other ways</Button>
					{#if isReady}<Button type="submit" disabled={isSaving}>Add agent</Button>{/if}
				</Dialog.Footer>
			</form>
		{/if}
	</Dialog.Content>
</Dialog.Root>
