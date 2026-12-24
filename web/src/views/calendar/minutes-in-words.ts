export function minutesInWords(count: number): string {
  return count === 1 ? "1 minute" : `${count.toString()} minutes`;
}
