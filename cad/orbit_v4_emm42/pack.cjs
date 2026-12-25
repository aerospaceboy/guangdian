const fs=require('fs'),path=require('path'),es=require('esbuild');
let dir=process.argv[2]||'review',s=JSON.parse(fs.readFileSync(dir+'/model.json'));
for(let k in s.parts)s.parts[k].data=fs.readFileSync(dir+'/mesh/'+k+'.stl').toString('base64');
const rows=fs.readFileSync(dir+'/plates.csv','utf8').trim().split(/\r?\n/).slice(1).map(x=>x.split(','));
for(let k in s.parts)s.parts[k].plates=[...new Set(rows.filter(r=>r[2]===k).map(r=>r[0].slice(0,2)))];
const js=es.buildSync({entryPoints:['viewer.js'],bundle:true,minify:true,write:false,nodePaths:process.env.NODE_PATH?process.env.NODE_PATH.split(path.delimiter):[],legalComments:'inline'}).outputFiles[0].text;
const license=fs.readFileSync(path.join(path.dirname(require.resolve('three')),'..','LICENSE'),'utf8');
let html=fs.readFileSync('template.html','utf8').replace('__DATA__',()=>JSON.stringify(s)).replace('__BUNDLE__',()=>js);
fs.writeFileSync(dir+'/Orbit_V4.html',html+'<!--'+license+'-->');