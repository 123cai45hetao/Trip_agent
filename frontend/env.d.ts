/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 后端根地址；模型和检索密钥只留在后端。 */
  readonly VITE_API_BASE?: string
  /**
   * 腾讯地图 JavaScript API GL 的浏览器端 key（可选）。
   * 它会随前端代码下发，必须配置域名白名单；不是后端的 TENCENT_MAP_KEY。
   */
  readonly VITE_TENCENT_MAP_KEY?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
