import { createApp } from 'vue'

import App from './App.vue'
import router from './router'
import { loadPublicConfig } from './services/config'
import './styles/base.css'

// 启动就预热运行期公开配置（地图 JS key 等），不阻塞首屏渲染
void loadPublicConfig()
createApp(App).use(router).mount('#app')
