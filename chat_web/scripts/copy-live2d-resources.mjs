/**
 * 将 CubismSdkForWeb 运行时资源复制到 public/live2d（构建前执行）
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, '../..');
const sdkRoot = path.join(root, 'CubismSdkForWeb-5-r.5');
const publicRoot = path.join(__dirname, '../public/live2d');

const copies = [
  { src: path.join(sdkRoot, 'Core'), dst: path.join(publicRoot, 'Core') },
  { src: path.join(sdkRoot, 'Samples/Resources'), dst: path.join(publicRoot, 'Resources') },
  { src: path.join(sdkRoot, 'Framework/Shaders'), dst: path.join(publicRoot, 'Framework/Shaders') },
];

for (const { src, dst } of copies) {
  if (!fs.existsSync(src)) {
    console.warn(`[copy-live2d] 跳过缺失目录: ${src}`);
    continue;
  }
  if (fs.existsSync(dst)) fs.rmSync(dst, { recursive: true, force: true });
  fs.cpSync(src, dst, { recursive: true });
  console.log(`[copy-live2d] ${path.basename(src)} -> ${dst}`);
}
