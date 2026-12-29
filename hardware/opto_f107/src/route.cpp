// Two-layer local grid router, coordinates in millimetres. Each tree grows
// from existing copper, without relaxing obstacles on retry.
#include <bits/stdc++.h>
using namespace std;
constexpr int X=1001,Y=721,N=X*Y;
constexpr double pitch=.1,vr=.32;
struct P{int l; double x,y;};
struct Shape{string net; int l; double x,y,a,b,r; int kind;};
struct Edge{string net;int l;double x,y,u,v,w;};
vector<Edge> traces;
vector<Shape> obs;
map<string,vector<P>> pins;
int cost[2*N],prevnode[2*N];
unsigned char blocked[2*N],novia[N],shadow[N];
const int delta[8]={1,1+X,X,X-1,-1,-X-1,-X,1-X};
int id(int l,double x,double y){return max(l,0)*N+int(round(y/pitch))*X+int(round(x/pitch));}
double xx(int n){return n%X*pitch;}
double yy(int n){return n%N/X*pitch;}
void trace(string k,int l,double x,double y,double a,double b,double w){
 if(l<0)obs.push_back({k,-1,x,y,x,y,w/2,2});
 else obs.push_back({k,l,x,y,a,b,w/2,1});
 traces.push_back({k,l,x,y,a,b,w});
}
void mask(const string &k,double width){
 memset(blocked,0,sizeof blocked);memset(novia,0,sizeof novia);
 for(auto &o:obs){
  const bool same=k==o.net;
  double space=o.kind==3?.38:.191;
  double d=space+width/2+o.r,vd=vr+o.r+space;
  if(o.kind==0)vd=max(vd,same?.56:.53);
  if(o.kind==2)vd=max(vd,.89);
  if(same && o.kind==1)continue;
  double m=max(vd,d);
  int x0=max(0,int((min(o.x,o.a)-m)*10)),x1=min(X-1,int((max(o.x,o.a)+m)*10)+1);
  int y0=max(0,int((min(o.y,o.b)-m)*10)),y1=min(Y-1,int((max(o.y,o.b)+m)*10)+1);
  for(int j=y0;j<=y1;j++) for(int i=x0;i<=x1;i++){
   double x=i*pitch,y=j*pitch,q;
   if(o.kind==0){
    double u=max(0.,max(o.x-x,x-o.a)),v=max(0.,max(o.y-y,y-o.b));q=u*u+v*v;
   }else{
    double dx=o.a-o.x,dy=o.b-o.y;
    double t=(dx==0&&dy==0)?0:clamp(((x-o.x)*dx+(y-o.y)*dy)/(dx*dx+dy*dy),0.,1.);
    x-=o.x+t*dx;y-=o.y+t*dy;q=x*x+y*y;
   }
   int n=j*X+i;
   if(q<vd*vd)novia[n]=1;
   if(q<d*d&&!same){if(o.l!=1)blocked[n]=1;if(o.l!=0)blocked[n+N]=1;}
  }
 }
 for(int j=0;j<Y;j++)for(int i=0;i<X;i++){
  int n=j*X+i;
  if(i<7||i>X-8||j<7||j>Y-8){blocked[n]=blocked[n+N]=novia[n]=1;}
  // Keep an uninterrupted return plane under the crystal and USB link.
  if((i>=580&&i<=620&&j>=453&&j<640)||(i>566&&i<621&&j>=243&&j<=325)){
   blocked[n+N]=1;
   if(i>582&&i<616&&j>=480&&j<=635&&!(i>=596&&i<=604&&j>=580&&j<=587))novia[n]=1;
   if(i>573&&i<615&&j>=250&&j<=318)novia[n]=1;
  }
  if(i>557&&i<643&&j>=641)novia[n]=1;
 }
}
struct Cell{int f,g,n;bool operator<(const Cell&c)const{return f!=c.f?f>c.f:g<c.g;}};
vector<int> route(vector<int> &tree,P goal,double width,bool sink=false){
 int g=id(0,goal.x,goal.y),gx=g%X,gy=g/X;
 auto estimate=[&](int n){
  if(sink)return 0;
  int a=abs(n%X-gx),b=abs(n%N/X-gy);
  return 10*max(a,b)+4*min(a,b)+((goal.l>=0&&n/N!=goal.l)?155:0);
 };
 priority_queue<Cell> q;
 memset(cost,0x3f,sizeof(cost));
 for(int n:tree)if(!blocked[n]&&cost[n]){cost[n]=0;prevnode[n]=-1;q.push({estimate(n),0,n});}
 while(!q.empty()){
  auto [f,d,n]=q.top();q.pop();
  if(d!=cost[n])continue;
  if((sink&&!novia[n%N]&&(!blocked[n%N+N]||(n%X==600&&n/X>=580&&n/X<=587)))||(!sink&&n%N==g&&(goal.l<0||n/N==goal.l))){
   vector<int> path;while(n!=-1){path.push_back(n);n=prevnode[n];}
   reverse(path.begin(),path.end());return path;
  }
  for(int z=0;z<=8;z++){
   if(z==8&&(sink||novia[n%N]||width>.63))continue;
   int m=z==8?(n<N?n+N:n-N):n+delta[z];
   if(blocked[m])continue;
   if((z&1)&&blocked[n+delta[z-1]]&&blocked[n+delta[(z+1)%8]])continue;
   int nd=d+(z==8?255:(z%2?14:10)+(n>=N?3:0));
   if(prevnode[n]>=0&&z!=8&&m-n!=n-prevnode[n])nd+=37;
   if(nd<cost[m]){cost[m]=nd;prevnode[m]=n;q.push({nd+estimate(m),nd,m});}
  }
 }
 return {};
}
void addpin(vector<int>&tree,P p){
 tree.push_back(id(0,p.x,p.y));if(p.l<0)tree.push_back(id(1,p.x,p.y));
}
void commit(string net,vector<int>&path,double width){
 for(int i=0,j=0;i+1<(int)path.size();i=j){
  int a=path[i],d=path[i+1]-a;j=i+1;
  if(abs(d)==N){trace(net,-1,xx(a),yy(a),xx(a),yy(a),2*vr);continue;}
  while(j+1<(int)path.size()&&path[j+1]-path[j]==d)j++;
  trace(net,a/N,xx(a),yy(a),xx(path[j]),yy(path[j]),width);
 }
}
bool make(string net,double width,int first){
 vector<P> p=pins[net];
 vector<int> tree;
 vector<P> done{p[first]};addpin(tree,p[first]);p.erase(p.begin()+first);
 mask(net,width);
 while(!p.empty()){
  double best=1e9;int k=0;
  for(int i=0;i<(int)p.size();i++)for(auto &s:done){
   double d=hypot(s.x-p[i].x,s.y-p[i].y);
   if(d<best){best=d;k=i;}
  }
  auto path=route(tree,p[k],width);
  if(path.empty())return false;
  tree.insert(tree.end(),path.begin(),path.end());
  addpin(tree,p[k]);done.push_back(p[k]);p.erase(p.begin()+k);
  int old=obs.size();commit(net,path,width);
  for(int i=old;i<(int)obs.size();i++)if(obs[i].kind==2){
   int n=id(0,obs[i].x,obs[i].y);
   for(int y=-9;y<=9;y++)for(int x=-9;x<=9;x++)if(x*x+y*y<80)novia[n+y*X+x]=1;
  }
 }
 return true;
}
int main(){
 string ty,k;double x,y,u,v,w;int l;
 while(cin>>ty){
  if(ty=="rect"){
   cin>>k>>l>>x>>y>>u>>v;
   obs.push_back({k,l,x-u/2,y-v/2,x+u/2,y+v/2,0,0});
   if(k!="_")pins[k].push_back({l,x,y});
  }else if(ty=="keep"){
   cin>>x>>y>>w;obs.push_back({"_",-1,x,y,x,y,w,3});
  }else if(ty=="manual"){
   cin>>k>>l>>x>>y>>u>>v>>w;trace(k,l,x,y,u,v,w);
  }else if(ty=="ground"){
   vector<P> anchors;
   for(auto p:pins["GND"])if(p.l<0)anchors.push_back(p);
   for(auto p:pins["GND"])if(p.l==0){
    mask("GND",.20); vector<int> tree;addpin(tree,p);
    auto path=route(tree,p,.20,true);
    if(path.empty())cerr<<"ground failed "<<p.x<<" "<<p.y<<"\n";
    else{
     int n=path.back(); double a=xx(n),b=yy(n);
     for(P t:anchors)if(hypot(t.x-p.x,t.y-p.y)<2.15){
      auto alt=route(tree,t,.20);
      if(alt.size()&&alt.size()<path.size()+7&&alt.back()<N){
       path=alt;n=-1;break;
      }
     }
     commit("GND",path,.20);
     if(n!=-1){trace("GND",-1,a,b,a,b,.64);anchors.push_back({0,a,b});}
    }
   }
  }else if(ty=="net"){
   cin>>k>>w;
   bool ok=false;
   for(int i=0;i<min(4,(int)pins[k].size());i++){
    int n=obs.size(),t=traces.size();
    if(make(k,w,i)){ok=true;break;}
    obs.resize(n);traces.resize(t);
   }
   if(!ok)cerr<<"failed "<<k<<" "<<w<<"\n";
  }
 }
 for(auto &t:traces)cout<<t.net<<" "<<t.l<<" "<<t.x<<" "<<t.y<<" "<<t.u<<" "<<t.v<<" "<<t.w<<"\n";
}
