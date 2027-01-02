<!-- Which agent on which computer, for one that a connector opens. -->
<script lang="ts">
	import LinkComputer from './LinkComputer.svelte';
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
	}

	let { computer = $bindable(), program = $bindable(), folder = $bindable(), onchoose }: Props = $props();

	const id = $props.id();
	const online = $derived(computers.filter((other) => other.isOnline));

	let isLinking = $state(false);

	function choose(computerId: string, agent: { id: string; name: string }) {
		computer = computerId;
		program = agent.id;
		onchoose(agent.name);
	}
</script>

{#if isLinking || !online.length}
	<LinkComputer onlinked={() => (isLinking = false)} />
	{#if online.length}
		<Button variant="outline" onclick={() => (isLinking = false)}>Back to the agents</Button>
	{/if}
{:else}
	{#each online as { id: computerId, name, programs } (computerId)}
		<fieldset>
			<legend class="mb-1.5">Agents on {name}</legend>
			<div class="divide-y rounded-lg border">
				{#each programs as agent (agent.id)}
					<label class={['flex gap-3 px-3 py-2.5', !agent.problem && 'cursor-pointer']}>
						<input
							type="radio"
							name="program"
							checked={computer === computerId && program === agent.id}
							disabled={!!agent.problem}
							onchange={() => choose(computerId, agent)}
							class="mt-0.5 size-4 shrink-0 accent-primary"
						/>
						<span class="min-w-0">
							{agent.name}
							{#if agent.problem}
								<span class="block text-xs text-muted-foreground">
									{agent.problem}
									{#if agent.command}
										Run this on {name}, and it shows up here as ready:
										<code class="mt-1 block rounded-md bg-muted px-2 py-1 break-all select-all">{agent.command}</code>
									{/if}
								</span>
							{/if}
						</span>
					</label>
				{:else}
					<p class="px-3 py-2.5 text-muted-foreground">No agents were found on this computer.</p>
				{/each}
			</div>
		</fieldset>
	{/each}
	<div><Button variant="outline" size="sm" onclick={() => (isLinking = true)}>Link another computer</Button></div>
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
			One that's already on that computer. The agent works there, but isn't limited to it.
		</p>
	</div>
{/if}
