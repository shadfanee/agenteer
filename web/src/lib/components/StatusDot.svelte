<script lang="ts" module>
	import type { AgentState } from '#lib/host.svelte.js';

	export const stateTitles: Record<AgentState, string> = {
		ready: 'Ready',
		waking: 'Waking up',
		asleep: 'Asleep',
		offline: 'Offline',
		unknown: 'Not connected'
	};
</script>

<script lang="ts">
	let { color, pulses = false }: { color: 'green' | 'orange' | 'gray'; pulses?: boolean } = $props();

	const colors = { green: 'bg-green-500', orange: 'bg-orange-500', gray: 'bg-muted-foreground/50' };
</script>

<span aria-hidden="true" class={['size-2.5 shrink-0 rounded-full', colors[color], pulses && 'animate-pulse']}></span>
