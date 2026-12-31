<script lang="ts">
	import Info from '@lucide/svelte/icons/info';
	import PasswordInput from '#lib/components/PasswordInput.svelte';
	import SignInCard from '#lib/components/SignInCard.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { setUp } from '#lib/session.js';

	const shortest = 12; // characters, as the server requires

	let code = $state('');
	let username = $state('admin');
	let password = $state('');
	let repeated = $state('');
	let isHelpOpen = $state(false);
	let field = $state<HTMLInputElement | null>(null);

	// The box that the server prints, as in show_setup_code in commands.py.
	const line = `+${'-'.repeat(29)}+`;
	const example = [line, `|${' '.repeat(29)}|`, '|   XXXXX-XXXXX-XXXXX-XXXXX   |', `|${' '.repeat(29)}|`, line].join('\n');

	$effect(() => field?.focus());

	async function submit() {
		if (password.length < shortest) throw new Error(`Use at least ${shortest} characters for the password.`);
		if (password !== repeated) throw new Error("The two passwords aren't the same.");
		await setUp(code, username, password);
	}
</script>

<SignInCard title="Create the admin account" button="Create account" {submit}>
	<div class="grid gap-1.5">
		<div class="flex items-center gap-1">
			<Label for="code" class="font-normal">Setup code</Label>
			<Button
				variant="ghost"
				size="icon"
				class="size-6 text-muted-foreground"
				aria-label="Where to find the setup code"
				onclick={() => (isHelpOpen = true)}
			>
				<Info class="size-4" />
			</Button>
		</div>
		<Input
			id="code"
			class="font-mono"
			autocomplete="off"
			spellcheck={false}
			required
			bind:value={code}
			bind:ref={field}
		/>
	</div>
	<div class="grid gap-1.5">
		<Label for="username" class="font-normal">Username</Label>
		<Input
			id="username"
			autocomplete="username"
			autocapitalize="none"
			spellcheck={false}
			required
			maxlength={60}
			bind:value={username}
		/>
	</div>
	<div class="grid gap-1.5">
		<Label for="password" class="font-normal">Password</Label>
		<PasswordInput
			id="password"
			autocomplete="new-password"
			required
			bind:value={password}
			aria-describedby="password-help"
		/>
		<p id="password-help" class="text-xs text-muted-foreground">At least {shortest} characters.</p>
	</div>
	<div class="grid gap-1.5">
		<Label for="repeated" class="font-normal">Password again</Label>
		<PasswordInput id="repeated" autocomplete="new-password" required bind:value={repeated} />
	</div>
</SignInCard>

<Dialog.Root bind:open={isHelpOpen}>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title>Where to find the setup code</Dialog.Title>
			<Dialog.Description>Agenteller shows it when it starts, in a box like this:</Dialog.Description>
		</Dialog.Header>
		<pre class="overflow-x-auto rounded-md border bg-muted p-3 text-center font-mono text-xs"><span class="inline-block text-left"
				>{example}</span
			></pre>
		<div class="grid gap-1.5 text-sm">
			<p><strong class="font-semibold">With Docker,</strong> run this in the agenteller folder:</p>
			<code class="rounded-md bg-muted px-2 py-1.5 text-xs select-all">docker compose logs agenteller</code>
		</div>
		<p class="text-sm">
			<strong class="font-semibold">Without Docker,</strong> look in the terminal where Agenteller is running.
		</p>
		<p class="text-sm text-muted-foreground">If there are several codes, use the last one.</p>
	</Dialog.Content>
</Dialog.Root>
