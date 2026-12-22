import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  getTencentMapKey,
  loadTencentMapSdk,
  resetTencentMapSdkLoaderForTests,
  TencentMapSdkError,
  type TencentMapNamespace,
} from '@/services/tencentMap'

const WEB_SERVICE_KEY = 'test-webservice-key'
const BROWSER_KEY = 'unit-browser-key'

function fakeTMap(): TencentMapNamespace {
  return { __fake: true } as unknown as TencentMapNamespace
}

function currentTMap(): TencentMapNamespace | undefined {
  return (window as Window & { TMap?: TencentMapNamespace }).TMap
}

function injectedScript(): HTMLScriptElement | null {
  return document.getElementById('tripick-tencent-map-sdk') as HTMLScriptElement | null
}

function scriptCallbackName(script: HTMLScriptElement): string {
  const callback = new URL(script.src).searchParams.get('callback')
  if (!callback) throw new Error('injected script is missing its JSONP callback')
  return callback
}

function fireCallback(script: HTMLScriptElement, sdk: TencentMapNamespace | null): void {
  const scope = window as unknown as Record<string, unknown>
  const callback = scope[scriptCallbackName(script)]
  expect(callback).toBeTypeOf('function')
  if (sdk) scope.TMap = sdk
  ;(callback as () => void)()
}

async function expectFailure(promise: Promise<unknown>, reason: string): Promise<TencentMapSdkError> {
  let caught: unknown
  try {
    await promise
  } catch (error) {
    caught = error
  }
  expect(caught).toBeInstanceOf(TencentMapSdkError)
  const sdkError = caught as TencentMapSdkError
  expect(sdkError.reason).toBe(reason)
  expect(sdkError.name).toBe('TencentMapSdkError')
  expect(sdkError.message).not.toContain(WEB_SERVICE_KEY)
  return sdkError
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubEnv('VITE_TENCENT_MAP_KEY', `  ${BROWSER_KEY}  `)
  Reflect.deleteProperty(window, 'TMap')
  resetTencentMapSdkLoaderForTests()
})

afterEach(() => {
  resetTencentMapSdkLoaderForTests()
  Reflect.deleteProperty(window, 'TMap')
  vi.useRealTimers()
  vi.unstubAllEnvs()
})

describe('getTencentMapKey', () => {
  it('读取浏览器端 key 并去掉首尾空白', () => {
    expect(getTencentMapKey()).toBe(BROWSER_KEY)
  })

  it('没有配置时返回空字符串', () => {
    vi.stubEnv('VITE_TENCENT_MAP_KEY', '   ')
    expect(getTencentMapKey()).toBe('')
  })

  it('默认使用浏览器端环境变量；这里不会请求 webservice key', async () => {
    vi.stubEnv('TENCENT_MAP_KEY', WEB_SERVICE_KEY)
    vi.stubEnv('VITE_TENCENT_MAP_KEY', '')
    const error = await expectFailure(loadTencentMapSdk(), 'missing-key')
    expect(error.message).not.toContain(WEB_SERVICE_KEY)
    expect(injectedScript()).toBeNull()
  })
})

describe('loadTencentMapSdk', () => {
  it('没有 key 时立即拒绝且不注入脚本', async () => {
    await expectFailure(loadTencentMapSdk('   '), 'missing-key')
    await expectFailure(loadTencentMapSdk(''), 'missing-key')
    expect(injectedScript()).toBeNull()
  })

  it('页面已经加载过 TMap 时直接复用，不再注入脚本', async () => {
    const sdk = fakeTMap()
    ;(window as Window & { TMap?: TencentMapNamespace }).TMap = sdk

    await expect(loadTencentMapSdk(BROWSER_KEY)).resolves.toBe(sdk)
    expect(injectedScript()).toBeNull()
  })

  it('按 URL 约定加载 GL SDK，JSONP 回调到达后返回 TMap 并保留脚本', async () => {
    const promise = loadTencentMapSdk(BROWSER_KEY)
    const script = injectedScript()

    expect(script).not.toBeNull()
    expect(script?.async).toBe(true)
    expect(script?.parentElement).toBe(document.head)
    expect(script?.dataset.loading).toBe('true')
    const url = new URL(script!.src)
    expect(`${url.origin}${url.pathname}`).toBe('https://map.qq.com/api/gljs')
    expect(url.searchParams.get('v')).toBe('1.exp')
    expect(url.searchParams.get('key')).toBe(BROWSER_KEY)
    expect(url.searchParams.get('callback')).toMatch(/^__tripickTencentMapReady_\d+_\d+$/)

    const callbackName = scriptCallbackName(script!)
    const sdk = fakeTMap()
    fireCallback(script!, sdk)

    await expect(promise).resolves.toBe(sdk)
    expect((window as unknown as Record<string, unknown>)[callbackName]).toBeUndefined()
    expect(script?.isConnected).toBe(true)
    expect(script?.dataset.loading).toBeUndefined()
    expect(currentTMap()).toBe(sdk)
  })

  it('同一 key 的并发调用复用同一个加载 Promise 和脚本', async () => {
    const first = loadTencentMapSdk(BROWSER_KEY)
    const second = loadTencentMapSdk(` ${BROWSER_KEY} `)
    const scripts = document.querySelectorAll('#tripick-tencent-map-sdk')

    expect(second).toBe(first)
    expect(scripts).toHaveLength(1)

    const sdk = fakeTMap()
    fireCallback(scripts[0] as HTMLScriptElement, sdk)

    await expect(Promise.all([first, second])).resolves.toEqual([sdk, sdk])
    await expect(loadTencentMapSdk(BROWSER_KEY)).resolves.toBe(sdk)
    expect(document.querySelectorAll('#tripick-tencent-map-sdk')).toHaveLength(1)
  })

  it('脚本 onerror 时以 load-failed 拒绝、清掉脚本和回调，之后可以重试', async () => {
    const failed = loadTencentMapSdk(BROWSER_KEY)
    const firstScript = injectedScript()!
    const firstCallback = scriptCallbackName(firstScript)
    const failure = expectFailure(failed, 'load-failed')

    firstScript.onerror?.(new Event('error'))
    await failure

    expect((window as unknown as Record<string, unknown>)[firstCallback]).toBeUndefined()
    expect(injectedScript()).toBeNull()

    const retried = loadTencentMapSdk(BROWSER_KEY)
    const secondScript = injectedScript()
    expect(secondScript).not.toBeNull()
    expect(secondScript).not.toBe(firstScript)
    fireCallback(secondScript!, fakeTMap())
    await expect(retried).resolves.toEqual({ __fake: true })
  })

  it('脚本触发了 load 但 TMap 不存在时以 unavailable 拒绝并完成清理', async () => {
    const pending = loadTencentMapSdk(BROWSER_KEY)
    const script = injectedScript()!
    const callbackName = scriptCallbackName(script)
    const failure = expectFailure(pending, 'unavailable')

    script.onload?.(new Event('load'))
    await failure
    expect((window as unknown as Record<string, unknown>)[callbackName]).toBeUndefined()
    expect(injectedScript()).toBeNull()
  })

  it('JSONP 回调提前到达但 TMap 不存在时以 unavailable 拒绝', async () => {
    const pending = loadTencentMapSdk(BROWSER_KEY)
    const script = injectedScript()!
    const failure = expectFailure(pending, 'unavailable')

    fireCallback(script, null)
    await failure
    expect(injectedScript()).toBeNull()
  })

  it('默认超时为 12 秒：11.999 秒仍等待，到点后以 timeout 拒绝并允许重试', async () => {
    const pending = loadTencentMapSdk(BROWSER_KEY)
    const script = injectedScript()!
    const callbackName = scriptCallbackName(script)
    let settled = false
    pending.then(
      () => { settled = true },
      () => { settled = true },
    )
    const failure = expectFailure(pending, 'timeout')

    await vi.advanceTimersByTimeAsync(11_999)
    expect(settled).toBe(false)
    await vi.advanceTimersByTimeAsync(1)
    await failure
    expect((window as unknown as Record<string, unknown>)[callbackName]).toBeUndefined()
    expect(injectedScript()).toBeNull()

    const retried = loadTencentMapSdk(BROWSER_KEY)
    expect(injectedScript()).not.toBeNull()
    fireCallback(injectedScript()!, fakeTMap())
    await expect(retried).resolves.toEqual({ __fake: true })
  })

  it('支持自定义超时；迟到的回调被忽略，不会复活已清理的脚本', async () => {
    const pending = loadTencentMapSdk(BROWSER_KEY, { timeoutMs: 25 })
    const script = injectedScript()!
    const callbackName = scriptCallbackName(script)
    const lateCallback = (window as unknown as Record<string, unknown>)[callbackName]
    const failure = expectFailure(pending, 'timeout')

    await vi.advanceTimersByTimeAsync(25)
    await failure

    const scope = window as unknown as Record<string, unknown>
    scope.TMap = fakeTMap()
    expect(() => (lateCallback as () => void)()).not.toThrow()
    expect(injectedScript()).toBeNull()
  })

  it('超时前成功会清掉定时器，不会在之后误判失败', async () => {
    const pending = loadTencentMapSdk(BROWSER_KEY, { timeoutMs: 50 })
    const script = injectedScript()!
    fireCallback(script, fakeTMap())
    await expect(pending).resolves.toEqual({ __fake: true })

    await vi.advanceTimersByTimeAsync(100)
    expect(injectedScript()).toBe(script)
  })
})
