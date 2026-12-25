from mix import *
from coverage import options
for k,mode in [('mixed','mix'),('mixed2','mix'),('rails','slide'),('near','overhead'),('sides','overhead')]:
 validate(options[k],mode,tag='final_'+k)
