// Stands in for the real sign-in until the server has one. It protects nothing.
const key = 'agenteller.preview-session';

export const session = {
	isSignedIn: () => sessionStorage.getItem(key) !== null,
	signIn: () => sessionStorage.setItem(key, 'yes'),
	signOut: () => sessionStorage.removeItem(key)
};
