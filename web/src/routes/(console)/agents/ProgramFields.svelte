<!-- Which agent on which computer, for one that a connector opens. First a computer is linked, and then the rest is asked. -->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import LinkComputer from './LinkComputer.svelte';
	import StatusDot from '#lib/components/StatusDot.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { computers } from '#lib/host.svelte.js';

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

{#if isLinking}
	<div class="rounded-lg bg-muted p-3">
		<h3 class="font-medium">Your agent needs ACP</h3>
		<p class="mt-0.5 text-muted-foreground">
			The <a href="https://agentclientprotocol.com" target="_blank" rel="noreferrer" class="underline underline-offset-4"
				>Agent Client Protocol</a
			> is the language Agenteller uses to talk to agents. Your agent's website says whether it supports it. Claude Code is the one exception:
			it works without ACP.
		</p>
	</div>
	{#if offline.length && !online.length}
		<p>
			<span class="font-medium">{offline.map((other) => other.name).join(', ')}</span>
			{offline.length === 1 ? 'is' : 'are'} already added, but can't be reached. If it's on, run <code>agenteller-connector start</code> there.
		</p>
	{/if}
	<LinkComputer onlinked={linked} />
	{#if online.length}
		<div><Button variant="outline" size="sm" onclick={() => (wantsToLink = false)}>Go back to {online[0].name}</Button></div>
	{/if}
{:else}
	<fieldset>
		<legend class="mb-2 font-medium">Computer</legend>
		<div class="divide-y rounded-lg border">
			{#each online as other (other.id)}
				<label class="flex cursor-pointer items-center gap-3 px-3 py-2.5">
					{#if online.length > 1}
						<input
							type="radio"
							name="computer"
							checked={computer === other.id}
							onchange={() => chooseComputer(other.id)}
							class="size-4 shrink-0 accent-primary"
						/>
					{/if}
					<span class="min-w-0 flex-1 break-all">{other.name}</span>
					<span class="flex items-center gap-1.5 text-xs text-muted-foreground"><StatusDot color="green" />Connected</span>
				</label>
			{/each}
		</div>
		<Button variant="link" size="sm" class="mt-1 px-0" onclick={() => (wantsToLink = true)}>Use another computer</Button>
	</fieldset>
	{#if chosen}
		<fieldset>
			<legend class="mb-2 font-medium">Which agent do you want to use?</legend>
			<div class="divide-y rounded-lg border">
				{#each chosen.programs as agent (agent.id)}
					<label class="flex cursor-pointer items-center gap-3 px-3 py-2.5">
						<input
							type="radio"
							name="program"
							checked={program === agent.id}
							onchange={() => {
								program = agent.id;
								onchoose(agent.name);
							}}
							class="size-4 shrink-0 accent-primary"
						/>
						{agent.name}
					</label>
				{:else}
					<p class="px-3 py-2.5 text-muted-foreground">
						No agents were found on {chosen.name}. Once you install one, it shows up here by itself.
					</p>
				{/each}
			</div>
			<details class="mt-2 text-xs text-muted-foreground">
				<summary class="cursor-pointer">I don't see my agent</summary>
				<p class="mt-1">
					If it supports ACP, you can add it yourself. Run this on {chosen.name}, with your agent's name and the command that starts it in
					ACP mode:
				</p>
				<code class="mt-1 block rounded-md bg-muted px-2 py-1 break-all select-all">agenteller-connector add "Atlas" atlas --acp</code>
			</details>
		</fieldset>
	{/if}
	{#if chosen && program}
		<div class="grid gap-1.5">
			<Label for="{id}-folder">Which folder should it work in?</Label>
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
				A folder that's already on {chosen.name}, such as a project. The agent starts there, but can open others too.
			</p>
		</div>
		{@render nameField()}
		<p class="text-xs text-muted-foreground">
			You can't approve things from your phone yet. If the agent asks for permission, Agenteller says no.
		</p>
	{/if}
{/if}
