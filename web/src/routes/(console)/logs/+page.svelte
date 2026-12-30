<script lang="ts">
	import LogTable from '#lib/components/LogTable.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { logs } from '#lib/host.svelte.js';
</script>

<PageHeader title="Logs" description="What happened on this server, newest first." />
<LogTable entries={logs} showsAgent />
