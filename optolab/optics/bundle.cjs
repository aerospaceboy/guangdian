const path = require("node:path");
const modules=process.argv[2];
const esbuild=require(path.join(modules,"esbuild"));
const output=esbuild.buildSync({
  entryPoints:[path.join(__dirname,process.argv[3]==="surface"?"surface.js":"main.js")],write:false,nodePaths:[modules],
  format:"iife", target:"es2020", minify:true,legalComments:"inline",bundle:true,platform:"browser"
});
process.stdout.write(output.outputFiles[0].contents);
