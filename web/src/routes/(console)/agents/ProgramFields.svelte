<!-- Which agent on which computer, for one that a connector opens. Each step appears once the one before is done. -->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import LinkComputer from './LinkComputer.svelte';
	import { attempt } from '#lib/attempt.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { computers, setUpProgram } from '#lib/host.svelte.js';

	interface Props {
		computer: string;
		program: string;
		folder: string;
		/** Called with the name of the agent that was chosen. */
		onchoose: (name: string) => void;
		nameField: Snippet;
	}

	let { computer = $bindable(), program = $bindable(), folder = $bindable(), onchoose, nameField }: Props = $props();

	const id = $props.id();
	const online = $derived(computers.filter((other) => other.isOnline));
	const offline = $derived(computers.filter((other) => !other.isOnline));
	const chosen = $derived(online.find((other) => other.id === computer));

	let wantsToLink = $state(false);
	const isLinking = $derived(wantsToLink || !online.length);

	// With only one computer there is nothing to choose.
	$effect(() => {
		if (!chosen) chooseComputer(online.length === 1 ? online[0].id : '');
	});

	function chooseComputer(chosenId: string) {
		if (computer === chosenId) return;
		computer = chosenId;
		program = '';
	}

	function linked(computerId: string) {
		wantsToLink = false;
		chooseComputer(computerId);
	}
</script>

{#snippet heading(number: number, text: string)}
	<span class="flex items-center gap-2 font-medium">
		<span class="grid size-5 shrink-0 place-items-center rounded-full bg-muted text-xs">{number}</span>{text}
	</span>
{/snippet}

{#if isLinking}
	<section class="grid grid-cols-1 gap-3">
		<h3>{@render heading(1, 'Link the computer your agent is on')}</h3>
		{#if offline.length && !online.length}
			<p class="rounded-lg bg-muted p-3 text-xs">
				{offline.map((other) => other.name).join(', ')} {offline.length === 1 ? 'is' : 'are'} already linked, but not connected. Turn it on,
				or start its connector with <code>agenteller-connector start</code>.
			</p>
		{/if}
		<LinkComputer onlinked={linked} />
		{#if online.length}
			<div><Button variant="outline" size="sm" onclick={() => (wantsToLink = false)}>Use a linked computer</Button></div>
		{/if}
	</section>
{:else}
	<fieldset>
		<legend class="mb-2">{@render heading(1, 'Computer')}</legend>
		<div class="divide-y rounded-lg border">
			{#each online as other (other.id)}
				<label class="flex cursor-pointer gap-3 px-3 py-2.5">
					<input
						type="radio"
						name="computer"
						checked={computer === other.id}
						onchange={() => chooseComputer(other.id)}
						class="mt-0.5 size-4 shrink-0 accent-primary"
					/>
					<span class="min-w-0 break-all">{other.name}</span>
				</label>
			{/each}
			<div class="px-3 py-2"><Button variant="outline" size="sm" onclick={() => (wantsToLink = true)}>Link another computer</Button></div>
		</div>
	</fieldset>
	{#if chosen}
		<fieldset>
			<legend class="mb-2">{@render heading(2, `Agent on ${chosen.name}`)}</legend>
			<div class="divide-y rounded-lg border">
				{#each chosen.programs as agent (agent.id)}
					<div class="flex items-start justify-between gap-3 px-3 py-2.5">
						<label class={['flex min-w-0 flex-1 gap-3', !agent.problem && 'cursor-pointer']}>
							<input
								type="radio"
								name="program"
								checked={program === agent.id}
								disabled={!!agent.problem}
								onchange={() => {
									program = agent.id;
									onchoose(agent.name);
								}}
								class="mt-0.5 size-4 shrink-0 accent-primary"
							/>
							<span class="min-w-0">
								{agent.name}
								<span class="block text-xs text-muted-foreground" aria-live="polite">
									{#if agent.is_setting_up}
										Downloading its adapter, about 240 MB. You can choose it once that's done.
									{:else if agent.can_set_up && agent.problem}
										{agent.problem} Agenteller can download it there for you.
									{:else if agent.problem}
										{agent.problem}
										{#if agent.command}
											Run this on {chosen.name}, and it shows up here as ready:
											<code class="mt-1 block rounded-md bg-muted px-2 py-1 break-all select-all">{agent.command}</code>
										{/if}
									{:else}
										Ready
									{/if}
								</span>
							</span>
						</label>
						{#if agent.can_set_up && agent.problem}
							<Button
								variant="outline"
								size="sm"
								disabled={agent.is_setting_up}
								aria-label="Set up {agent.name}"
								onclick={() => attempt(setUpProgram(chosen.id, agent.id))}>{agent.is_setting_up ? 'Setting up…' : 'Set up'}</Button
							>
						{/if}
					</div>
				{:else}
					<p class="px-3 py-2.5 text-muted-foreground">No agents were found on this computer.</p>
				{/each}
			</div>
			<details class="mt-2 text-xs text-muted-foreground">
				<summary class="cursor-pointer">Is yours missing?</summary>
				<p class="mt-1">
					If it speaks the Agent Client Protocol (ACP), add it on {chosen.name} with a name and the command that starts it, such as:
				</p>
				<code class="mt-1 block rounded-md bg-muted px-2 py-1 break-all select-all">agenteller-connector add "Atlas" atlas --acp</code>
			</details>
		</fieldset>
	{/if}
	{#if chosen && program}
		<section class="grid grid-cols-1 gap-3">
			<h3>{@render heading(3, 'Folder and name')}</h3>
			<div class="grid gap-1.5">
				<Label for="{id}-folder" class="font-normal">Folder</Label>
				<Input
					id="{id}-folder"
					maxlength={1000}
					autocomplete="off"
					autocapitalize="none"
					spellcheck={false}
					required
					placeholder="~/projects/website"
					bind:value={folder}
					aria-describedby="{id}-folder-hint"
				/>
				<p id="{id}-folder-hint" class="text-xs text-muted-foreground">
					One that's already on {chosen.name}. The agent works there, but isn't limited to it.
				</p>
			</div>
			{@render nameField()}
		</section>
	{/if}
{/if}
