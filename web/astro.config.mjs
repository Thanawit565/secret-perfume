import { defineConfig } from 'astro/config';
import react from '@astrojs/react';
import tailwindcss from '@tailwindcss/vite';

// หน้า static (คลังวัตถุดิบ/หน้าความรู้) render เป็น HTML ล้วนเพื่อ SEO (PRD F1);
// islands ของ React ใช้เฉพาะ Builder / Chat / Order / Admin
export default defineConfig({
  integrations: [react()],
  vite: { plugins: [tailwindcss()] },
});
