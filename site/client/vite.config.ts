import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// The C# site's React parts (audit plan: "React where it earns it"). One file, islands.js, built
// into the site's wwwroot/client: each page part marked data-island="..." is taken over by its
// component, with the props the server wrote into it. Logic shared with the SvelteKit site that came
// before is imported from web/src/lib, so there is one copy of it.
export default defineConfig({
	plugins: [react()],
	// this folder's tsconfig for every file, the ones imported from web/ too
	tsconfig: 'tsconfig.json',
	// served from /client/, where the fantasy pages' parts are fetched from as they are needed
	base: '/client/',
	build: {
		outDir: '../TheCornerFC.Web/wwwroot/client',
		emptyOutDir: true,
		sourcemap: false,
		manifest: true,
		rollupOptions: {
			input: 'src/islands.tsx',
			// every file gets a hash of its content in its name, so each release asks for new files and
			// no browser or cache keeps an old copy. The page learns the entry's name from the manifest
			// (Site/ClientAssets.cs); the parts import it by the same name, so React is loaded once
			output: { entryFileNames: 'islands-[hash].js', chunkFileNames: '[name]-[hash].js', assetFileNames: '[name]-[hash][extname]' }
		}
	},
	test: { include: ['src/**/*.test.{ts,tsx}'], environment: 'node' }
});
