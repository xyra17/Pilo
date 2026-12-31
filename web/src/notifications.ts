type PermissionResult = NotificationPermission | 'unsupported'
type NativeNotifications = { postMessage: (action: 'status' | 'request') => Promise<PermissionResult> }
const bridge = (
  window as Window & { webkit?: { messageHandlers?: { piloNotifications?: NativeNotifications } } }
).webkit?.messageHandlers?.piloNotifications
export const inMacApp = !!bridge
export async function notificationPermission(request = false): Promise<PermissionResult> {
  if (bridge) return bridge.postMessage(request ? 'request' : 'status')
  if (!('Notification' in window)) return 'unsupported'
  return request ? Notification.requestPermission() : Notification.permission
}
