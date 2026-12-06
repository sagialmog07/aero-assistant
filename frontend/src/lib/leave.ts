/** Leave the app for another site. In its own file so that a test can watch it. */
export function leaveFor(address: string): void {
  window.location.assign(address);
}
