"""Exact maximal local demand contracts via coordinate dominance bitsets.

Same ordering, maximal rows, periods and covering map as ContractIndex. This
changes the implementation of the existing quotient, not the mathematical
contract definition. Can be shared by CICA and the B&BC baseline.
"""
import numpy as np

class SkylineIndex:
    def __init__(self,rows):
        self.rows=np.asarray(rows,dtype=np.int64)
        unique,first,inverse=np.unique(self.rows,axis=0,return_index=True,return_inverse=True)
        order=np.argsort(-unique.sum(axis=1),kind='stable')
        data=unique[order];U,D=data.shape
        # The wide, varying coordinates usually discriminate dominance earliest.
        features=np.argsort(-np.ptp(data,axis=0),kind='stable')
        masks={};keep_positions=[];kept=0;cover=np.full(U,-1,dtype=int)
        for k,row in enumerate(data):
            possible=kept
            for feature in features:
                if not possible:break
                key=int(feature),int(row[feature])
                if key not in masks:
                    masks[key]=int.from_bytes(np.packbits(data[:,feature]>=row[feature],bitorder='little').tobytes(),'little')
                possible &= masks[key]
            if possible:
                position=(possible&-possible).bit_length()-1
                cover[int(order[k])]=int(order[position])
            else:
                kept|=1<<k;keep_positions.append(k);cover[int(order[k])]=int(order[k])
        keep=order[keep_positions]
        self.maximal=unique[keep];self.periods=first[keep]
        position={int(k):i for i,k in enumerate(keep)}
        self.cover=np.asarray([position[int(cover[k])] for k in inverse],dtype=int)
        self.unique_count=U
        assert np.all(self.maximal[self.cover]>=self.rows)
