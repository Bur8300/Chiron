import { mkdir, readFile, writeFile } from 'node:fs/promises'
import openapiTS, { astToString } from 'openapi-typescript'
import ts from 'typescript'
import { parse } from 'yaml'

const contract = new URL('../../../contracts/openapi.yaml', import.meta.url)
const output = new URL('../../src/api/generated/', import.meta.url)
const schema = parse(await readFile(contract, 'utf8'))
const header = '// Generated from contracts/openapi.yaml. Run npm run api:generate. Do not edit.\n'
const ast = await openapiTS(schema, {
  transform(node) {
    if (node.type === 'string' && node.contentMediaType === 'application/octet-stream') {
      return ts.factory.createTypeReferenceNode('Blob')
    }
  },
})
const publicOperations = []
for (const [path, item] of Object.entries(schema.paths)) {
  for (const method of ['get', 'put', 'post', 'delete', 'patch', 'options', 'head', 'trace']) {
    const operation = item[method]
    if (operation && (operation.security ?? schema.security)?.length === 0) {
      publicOperations.push(`${method.toUpperCase()} ${path}`)
    }
  }
}
const files = {
  'schema.d.ts': header + astToString(ast),
  'public-operations.ts': header + `export const publicOperations: readonly string[] = ${JSON.stringify(publicOperations.sort(), null, 2)}\n`,
}
await mkdir(output, { recursive: true })
for (const [name, contents] of Object.entries(files)) {
  const path = new URL(name, output)
  if (process.argv.includes('--check')) {
    const existing = await readFile(path, 'utf8').catch(error => {
      if (error.code === 'ENOENT') return null
      throw error
    })
    if (existing !== contents) {
      console.error(`${name} is out of date. Run npm run api:generate.`)
      process.exitCode = 1
    }
  } else {
    await writeFile(path, contents)
    console.log(`Generated ${name}`)
  }
}
