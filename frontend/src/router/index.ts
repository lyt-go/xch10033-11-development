import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import SoilPollutionDashboard from '@/views/SoilPollutionDashboard.vue'
import DisclosureWorkflow from '@/views/DisclosureWorkflow.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/dashboard', name: 'dashboard', component: SoilPollutionDashboard },
    { path: '/disclosure-workflow', name: 'disclosure-workflow', component: DisclosureWorkflow },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
