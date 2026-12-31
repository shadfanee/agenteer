<script lang="ts">
	import LogBrowser from '#lib/components/LogBrowser.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
</script>

<PageHeader title="Logs" description="What happened on this server, newest first." />
<LogBrowser />
