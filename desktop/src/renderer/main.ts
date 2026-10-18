import { createApp } from 'vue'
import App from './App.vue'
import { apUI } from './ui/theme'
import '@lingyzh/ui/docs-base.css'
import '@lingyzh/ui/styles.css'
import './ui/tokens.css'
import './ui/base.css'
import '@lingyzh/ui/docs.css'

createApp(App).use(apUI).mount('#app')
