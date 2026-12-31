<script lang="ts">
	import Shield from '@lucide/svelte/icons/shield';
	import Smartphone from '@lucide/svelte/icons/smartphone';
	import RobotIcon from './RobotIcon.svelte';
	import { formatDay, formatTime } from '#lib/format.js';
	import { agents, type LogEntry } from '#lib/host.svelte.js';

	interface Props {
		/** Newest first. */
		entries: LogEntry[];
		showsAgent?: boolean;
		/** Shown when there are no entries. */
		empty?: string;
	}

	let { entries, showsAgent = false, empty = 'Nothing has happened yet' }: Props = $props();

	const icons = { agent: RobotIcon, device: Smartphone, security: Shield };
	const exact = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'medium' });

	const days = $derived.by(() => {
		const days: { title: string; entries: LogEntry[] }[] = [];
		for (const entry of entries) {
			const title = formatDay(entry.date);
			if (days.at(-1)?.title !== title) days.push({ title, entries: [] });
			days.at(-1)!.entries.push(entry);
		}
		return days;
	});
</script>

<div class="overflow-hidden rounded-lg border bg-card text-sm">
	{#each days as day (day.entries[0].id)}
		<section class="not-first:border-t">
			<h3 class="border-b bg-muted px-4 py-1.5 text-xs font-medium text-muted-foreground">{day.title}</h3>
			<ul class="divide-y">
				{#each day.entries as { id, date, text, detail, agentId, kind } (id)}
					{const Icon = $derived(icons[kind])}
					{const agent = $derived(showsAgent && agents.find((agent) => agent.id === agentId))}
					<li class="flex gap-3 px-4 py-2.5">
						<Icon class="mt-0.5 size-4 shrink-0 text-muted-foreground" />
						<span class="min-w-0 flex-1 break-words">
							{text}
							{#if agent || detail}
								<span class="mt-0.5 block text-xs text-muted-foreground">
									{#if agent}<a href="/agents/{agent.id}/logs/" class="font-medium underline-offset-4 hover:underline">{agent.name}</a>{/if}
									{#if agent && detail}·{/if}
									{detail}
								</span>
							{/if}
						</span>
						<time datetime={date.toISOString()} title={exact.format(date)} class="mt-0.5 shrink-0 text-xs text-muted-foreground tabular-nums">
							{formatTime(date)}
						</time>
					</li>
				{/each}
			</ul>
		</section>
	{:else}
		<p class="px-4 py-8 text-center text-muted-foreground">{empty}</p>
	{/each}
</div>
