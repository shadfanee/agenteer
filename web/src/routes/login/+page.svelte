<script lang="ts">
	import PasswordInput from '#lib/components/PasswordInput.svelte';
	import SignInCard from '#lib/components/SignInCard.svelte';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { signIn } from '#lib/session.js';

	let username = $state('admin');
	let password = $state('');
	let field = $state<HTMLInputElement | null>(null);

	// The username is usually right already, so typing the password can start right away.
	$effect(() => field?.focus());
</script>

<SignInCard title="Sign in" button="Sign in" submit={() => signIn(username, password)}>
	<div class="grid gap-1.5">
		<Label for="username" class="font-normal">Username</Label>
		<Input id="username" autocomplete="username" autocapitalize="none" spellcheck={false} required bind:value={username} />
	</div>
	<div class="grid gap-1.5">
		<Label for="password" class="font-normal">Password</Label>
		<PasswordInput id="password" autocomplete="current-password" required bind:value={password} bind:ref={field} />
	</div>
</SignInCard>
