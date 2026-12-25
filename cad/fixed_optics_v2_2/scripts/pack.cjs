const fs=require('fs'),path=require('path'),es=require('esbuild');
let dir=process.argv[2]||'.',s=JSON.parse(fs.readFileSync(dir+'/evidence/model.json'));
for(let k in s.parts)s.parts[k].data=fs.readFileSync(dir+'/stl/FX22_'+k+'.STL').toString('base64');
const js=es.buildSync({entryPoints:['scripts/viewer.js'],bundle:true,minify:true,write:false,nodePaths:process.env.NODE_PATH?process.env.NODE_PATH.split(path.delimiter):[],legalComments:'inline'}).outputFiles[0].text;
const license=fs.readFileSync(path.join(path.dirname(require.resolve('three')),'..','LICENSE'),'utf8');
let html=fs.readFileSync('scripts/template.html','utf8').replace('__DATA__',()=>JSON.stringify(s)).replace('__BUNDLE__',()=>js);
fs.writeFileSync(dir+'/Fixed_V22.html',html+'<!--'+license+'-->');