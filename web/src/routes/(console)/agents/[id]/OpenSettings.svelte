<!-- How long an agent on a computer stays open, and how much of it. Each change is saved at once. -->
<script lang="ts">
	import { attempt } from '#lib/attempt.js';
	import { changeOptions, type Agent, type ProgramOptions } from '#lib/host.svelte.js';

	let { agent, program }: { agent: Agent; program: NonNullable<Agent['program']> } = $props();

	const id = $props.id();
	const options = $derived(program.options);
	const times = [
		{ minutes: 5, title: '5 minutes' },
		{ minutes: 10, title: '10 minutes' },
		{ minutes: 30, title: '30 minutes' },
		{ minutes: 60, title: '1 hour' },
		{ minutes: 240, title: '4 hours' },
		{ minutes: 1440, title: '1 day' },
		{ minutes: 0, title: 'Never' }
	];
	const counts = [1, 2, 3, 5, 10, 20, 50];

	const save = (change: Partial<ProgramOptions>) => attempt(changeOptions(agent.id, { ...options, ...change }), 'Saved');
	const select = 'h-8 rounded-lg border bg-background px-2 outline-none focus-visible:ring-2 focus-visible:ring-ring';
</script>

{#snippet row(name: string, title: string, text: string, control: import('svelte').Snippet)}
	<div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 p-4">
		<div class="min-w-0 flex-1 basis-60">
			<label for="{id}-{name}" class="font-medium">{title}</label>
			<p id="{id}-{name}-hint" class="mt-0.5 text-muted-foreground">{text}</p>
		</div>
		{@render control()}
	</div>
{/snippet}

{#snippet time()}
	<select
		id="{id}-time"
		aria-describedby="{id}-time-hint"
		class={select}
		value={options.close_after}
		onchange={(event) => save({ close_after: Number(event.currentTarget.value) })}
	>
		{#each times as { minutes, title } (minutes)}<option value={minutes}>{title}</option>{/each}
		{#if !times.some(({ minutes }) => minutes === options.close_after)}
			<option value={options.close_after}>{options.close_after} minutes</option>
		{/if}
	</select>
{/snippet}

{#snippet count()}
	<select
		id="{id}-count"
		aria-describedby="{id}-count-hint"
		class={select}
		value={options.most_open}
		onchange={(event) => save({ most_open: Number(event.currentTarget.value) })}
	>
		{#each [...new Set([...counts, options.most_open])].sort((a, b) => a - b) as number (number)}
			<option value={number}>{number}</option>
		{/each}
	</select>
{/snippet}

{#snippet tasks()}
	<input
		id="{id}-tasks"
		type="checkbox"
		aria-describedby="{id}-tasks-hint"
		class="size-5 accent-primary"
		checked={options.waits_for_tasks}
		onchange={(event) => save({ waits_for_tasks: event.currentTarget.checked })}
	/>
{/snippet}

<div class="divide-y rounded-lg border bg-card text-sm">
	{@render row('time', 'Close when not used for', 'Closing frees memory. Your next message opens it again, and it remembers your chats.', time)}
	{@render row('count', 'Chats kept open', 'More can make switching between chats faster, but use more memory.', count)}
	{#if program.reportsTasks}
		{@render row('tasks', 'Wait for background tasks', `${agent.name} stays open until they're done. Otherwise, closing it stops them too.`, tasks)}
	{/if}
</div>
{#if !program.reportsTasks}
	<p class="mt-2 text-xs text-muted-foreground">
		Agenteller can't see what {agent.name} runs in the background, and closing it can stop that. Choose Never if it has to go on.
	</p>
{/if}
