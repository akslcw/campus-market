import { RUN_ROOT } from './helpers'
import { teardownRun } from './run-teardown'

/** 收尾钩子：逻辑全在 `run-teardown.ts`（那里能被直接测到）。 */
export default async function globalTeardown(): Promise<void> {
  teardownRun(RUN_ROOT)
}
